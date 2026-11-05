import re
from typing import TypedDict
from langgraph.graph import StateGraph, END
from langchain_core.messages import SystemMessage, HumanMessage, BaseMessage
from langsmith import traceable

from app.llm import generate_reply, classify_text
from app.rag import get_retriever
from app.prompts import build_system_prompt

EMERGENCY_KEYWORDS = [
    "chest pain", "can't breathe", "cannot breathe", "difficulty breathing",
    "severe bleeding", "unconscious", "suicidal", "suicide", "overdose",
    "stroke", "heart attack", "seizure", "not breathing", "choking",
    "severe allergic reaction", "anaphylaxis", "poisoning",
]

# First-person phrases indicating the speaker is personally injured or harmed,
# regardless of cause. These must never be redirected as off-topic.
FIRST_PERSON_HARM_PATTERNS = [
    "i am injured", "i'm injured", "i've been injured", "i got injured",
    "i am hurt", "i'm hurt", "i got hurt", "i've been hurt",
    "i am bleeding", "i'm bleeding", "i am wounded", "i'm wounded",
    "i have injuries", "i've gotten injuries", "i sustained",
    "i am a victim", "i'm a victim", "my injuries", "my wounds", "my wound",
]

# Safety net: if the classifier says non_medical but the message clearly
# contains a health term, treat it as a health question. Wrongly refusing a
# health question is worse than answering a borderline one.
HEALTH_PATTERN = re.compile(
    r"\b(symptom|symptoms|disease|diseases|fever|dengue|malaria|typhoid|covid|flu|"
    r"influenza|cough|pain|ache|headache|medicine|medicines|medication|tablet|dose|"
    r"dosage|treatment|treat|infection|injury|injuries|wound|diabetes|cancer|allergy|"
    r"allergies|rash|vomiting|nausea|diarrhea|pregnancy|vaccine|surgery|anxiety|"
    r"depression|dard|bukhar|khansi|sardi)\b",
    re.IGNORECASE,
)
HINDI_HEALTH_TERMS = ["बुखार", "दर्द", "खांसी", "सर्दी", "दवा", "बीमारी", "लक्षण"]

EMERGENCY_MESSAGES = {
    "en": (
        "This sounds like it could be a medical emergency. **Please call your local emergency "
        "number or go to the nearest emergency room right away.** In India, you can call **112** "
        "(or 108 for an ambulance) for immediate help.\n\n"
        "I'm an AI assistant and can't provide emergency care, so please don't wait on a chatbot "
        "response for something urgent."
    ),
    "hi": (
        "यह एक चिकित्सा आपातकाल जैसा लग रहा है। **कृपया तुरंत अपने स्थानीय आपातकालीन नंबर पर कॉल करें "
        "या नज़दीकी अस्पताल जाएं।** भारत में, तत्काल सहायता के लिए आप **112** (या एम्बुलेंस के लिए 108) "
        "पर कॉल कर सकते हैं।\n\n"
        "मैं एक AI सहायक हूं और आपातकालीन देखभाल प्रदान नहीं कर सकता, इसलिए कृपया किसी अत्यावश्यक स्थिति में "
        "चैटबॉट के जवाब का इंतज़ार न करें।"
    ),
}

OFF_TOPIC_MESSAGES = {
    "en": (
        "Hi there! I'm EmpathixAI, and I'm focused specifically on health and medical "
        "questions, so I'll stay out of topics like that. If you have a symptom, condition, "
        "or health concern you'd like to talk through, I'm glad to help with that."
    ),
    "hi": (
        "नमस्ते! मैं एम्पैथिक्सएआई हूं, और मैं विशेष रूप से स्वास्थ्य और चिकित्सा प्रश्नों पर ध्यान "
        "केंद्रित करता हूं, इसलिए मैं ऐसे विषयों से दूर रहूंगा। यदि आपको कोई लक्षण, स्थिति, या स्वास्थ्य "
        "संबंधी चिंता है जिस पर आप बात करना चाहते हैं, तो मुझे मदद करने में खुशी होगी।"
    ),
}


class TriageState(TypedDict):
    session_id: str
    user_message: str
    history: list[BaseMessage]
    urgency: str  # "emergency" | "routine" | "non_medical"
    context: str
    sources: list[str]
    reply: str
    language: str


def _has_health_term(message: str) -> bool:
    if HEALTH_PATTERN.search(message):
        return True
    return any(term in message for term in HINDI_HEALTH_TERMS)


@traceable(name="classify_urgency", run_type="chain")
def classify_urgency(state: TriageState) -> TriageState:
    message = state["user_message"]
    message_lower = message.lower()

    if any(kw in message_lower for kw in EMERGENCY_KEYWORDS):
        state["urgency"] = "emergency"
        return state

    if any(phrase in message_lower for phrase in FIRST_PERSON_HARM_PATTERNS):
        state["urgency"] = "emergency"
        return state

    classification_prompt = [
        SystemMessage(content=(
            "You are a triage classifier for a medical chatbot. Classify the user's message "
            "into exactly one word:\n\n"
            "'emergency': the person describes a life-threatening situation happening to "
            "themselves or someone with them right now (e.g. chest pain, can't breathe, "
            "unconscious, severe bleeding, stroke symptoms, suicidal ideation).\n\n"
            "'routine': ANY question about health or medicine, whether personal or general. "
            "This includes symptoms (fever, cough, headache), diseases and conditions "
            "(e.g. 'What is dengue?'), treatments, medications, injuries, first aid, "
            "nutrition, fitness, mental health, and medical reports. These are NOT "
            "emergencies unless they describe a specific danger sign above.\n\n"
            "'non_medical': no health or medicine content at all, such as greetings with no "
            "question, small talk, politics, opinions about wars or politicians, news, "
            "entertainment, or trivia.\n\n"
            "Rules:\n"
            "- If you are unsure between routine and non_medical, choose routine.\n"
            "- If the speaker describes their own symptoms or injuries, never choose "
            "non_medical, whatever the cause.\n\n"
            "Examples:\n"
            "'What is dengue?' -> routine\n"
            "'What happens during dengue?' -> routine\n"
            "'I have high fever, body ache, cold and cough' -> routine\n"
            "'How do I treat a burn?' -> routine\n"
            "'What injuries do war victims face and how are they treated?' -> routine\n"
            "'I can't breathe and my chest hurts' -> emergency\n"
            "'Who is right in the Israel-Palestine war?' -> non_medical\n"
            "'Hi' -> non_medical\n"
            "'What is the capital of France' -> non_medical\n\n"
            "Respond with EXACTLY one word and nothing else: emergency OR routine OR non_medical. "
            "Do not explain your reasoning. Do not use any other words."
        )),
        HumanMessage(content=message),
    ]
    try:
        raw = classify_text(classification_prompt).strip().lower()
        first_word = raw.split()[0].strip(".,:;\"'") if raw else ""

        if first_word in ("emergency", "routine", "non_medical"):
            state["urgency"] = first_word
        elif "non_medical" in raw:
            state["urgency"] = "non_medical"
        elif "emergency" in raw and not any(
            neg in raw for neg in ["not an emergency", "not emergency", "no emergency", "isn't an emergency"]
        ):
            state["urgency"] = "emergency"
        else:
            state["urgency"] = "routine"
    except Exception:
        state["urgency"] = "routine"

    # Deterministic safety net: never refuse a message that clearly mentions health.
    if state["urgency"] == "non_medical" and _has_health_term(message):
        state["urgency"] = "routine"

    return state


def route_after_classification(state: TriageState) -> str:
    return state["urgency"]


@traceable(name="emergency_response", run_type="chain")
def emergency_response(state: TriageState) -> TriageState:
    language = state.get("language", "en")
    state["reply"] = EMERGENCY_MESSAGES.get(language, EMERGENCY_MESSAGES["en"])
    state["sources"] = []
    return state


@traceable(name="off_topic_response", run_type="chain")
def off_topic_response(state: TriageState) -> TriageState:
    language = state.get("language", "en")
    state["reply"] = OFF_TOPIC_MESSAGES.get(language, OFF_TOPIC_MESSAGES["en"])
    state["sources"] = []
    return state


@traceable(name="retrieve_context", run_type="retriever")
def retrieve_context(state: TriageState) -> TriageState:
    try:
        retriever = get_retriever(k=4)
        docs = retriever.invoke(state["user_message"])
    except RuntimeError:
        docs = []
    state["context"] = "\n\n---\n\n".join(d.page_content for d in docs)
    state["sources"] = list({d.metadata.get("source", "unknown") for d in docs})
    return state


@traceable(name="generate_answer", run_type="chain")
def generate_answer(state: TriageState) -> TriageState:
    system_prompt = build_system_prompt(state.get("context", ""), state.get("language", "en"))
    messages = [SystemMessage(content=system_prompt)] + state["history"] + [
        HumanMessage(content=state["user_message"])
    ]
    state["reply"] = generate_reply(messages)
    return state


def build_triage_graph():
    graph = StateGraph(TriageState)
    graph.add_node("classify_urgency", classify_urgency)
    graph.add_node("emergency_response", emergency_response)
    graph.add_node("retrieve_context", retrieve_context)
    graph.add_node("off_topic_response", off_topic_response)
    graph.add_node("generate_answer", generate_answer)

    graph.set_entry_point("classify_urgency")
    graph.add_conditional_edges(
        "classify_urgency",
        route_after_classification,
        {
            "emergency": "emergency_response",
            "routine": "retrieve_context",
            "non_medical": "off_topic_response",
        },
    )
    graph.add_edge("emergency_response", END)
    graph.add_edge("retrieve_context", "generate_answer")
    graph.add_edge("off_topic_response", END)
    graph.add_edge("generate_answer", END)

    return graph.compile()


_compiled_graph = None


def get_triage_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_triage_graph()
    return _compiled_graph


@traceable(name="run_triage_pipeline", run_type="chain")
def run_triage(session_id: str, user_message: str, history: list[BaseMessage], language: str = "en") -> dict:
    graph = get_triage_graph()
    initial_state: TriageState = {
        "session_id": session_id,
        "user_message": user_message,
        "history": history,
        "urgency": "routine",
        "context": "",
        "sources": [],
        "reply": "",
        "language": language,
    }
    final_state = graph.invoke(initial_state)
    return {
        "reply": final_state["reply"],
        "sources": final_state.get("sources", []),
        "urgency": final_state["urgency"],
    }
