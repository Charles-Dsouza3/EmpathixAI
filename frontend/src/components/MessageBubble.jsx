import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useTranslation } from "react-i18next";
import { useEffect, useState } from "react";
import { useAuth } from "../hooks/useAuth";
import { fetchImage } from "../api/client";

function formatTime(iso) {
  try {
    return new Date(iso).toLocaleTimeString("en-IN", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "Asia/Kolkata",
    });
  } catch {
    return "";
  }
}

// Models sometimes put <br> tags in their replies. Outside tables they become
// real line breaks. Inside table rows a line break would break the row, so
// they become spaces there.
function cleanModelMarkdown(text) {
  return text
    .split("\n")
    .map((line) =>
      line.trimStart().startsWith("|")
        ? line.replace(/<br\s*\/?>/gi, " ")
        : line.replace(/<br\s*\/?>/gi, "\n")
    )
    .join("\n");
}

const markdownComponents = {
  table: ({ node, ...props }) => (
    <div className="table-wrap">
      <table {...props} />
    </div>
  ),
};

export default function MessageBubble({ message }) {
  const { t } = useTranslation();
  const isUser = message.role === "user";

  const { user } = useAuth();
  const [imageUrl, setImageUrl] = useState(null);
  const { attachment_type, attachment_path, _localFile } = message;
  useEffect(() => {
    if (attachment_type !== "image") return;
    const controller = new AbortController();
    let url;
    async function load() {
      const blob = _localFile || await fetchImage(attachment_path, await user?.getIdToken(), controller.signal);
      if (!controller.signal.aborted) {
        url = URL.createObjectURL(blob);
        setImageUrl(url);
      }
    }
    load().catch(() => { if (!controller.signal.aborted) setImageUrl(null); });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [attachment_type, attachment_path, _localFile, user]);

  return (
    <div className="border-t border-hairline pt-4">
      <div className="flex items-baseline justify-between mb-1.5">
        <p className={`font-mono text-[10px] uppercase tracking-widest ${isUser ? "text-sage-dark" : "text-mist"}`}>
          {isUser ? t("patient") : "EmpathixAI"}
        </p>
        <p className="font-mono text-[10px] text-ink/30">
          {formatTime(message.created_at)} IST
        </p>
      </div>

      {!isUser && message.urgency === "emergency" && (
        <div className="mb-2 border border-pulse/40 bg-pulse/10 text-pulse text-xs font-mono px-3 py-2 rounded-sm">
          ⚠ Flagged as urgent by the triage agent
        </div>
      )}

      {message.attachment_type === "image" && imageUrl && (
        <img
          src={imageUrl}
          alt={message.attachment_filename || "Uploaded image"}
          className="mb-2 max-w-full sm:max-w-xs max-h-64 rounded-sm border border-hairline object-cover"
        />
      )}
      {message.attachment_type === "document" && (
        <div className="mb-2 inline-flex items-center gap-2 border border-hairline rounded-sm bg-mist/5 px-2 py-1.5">
          <span className="font-mono text-xs">📄</span>
          <span className="font-mono text-xs text-ink/70">{message.attachment_filename}</span>
        </div>
      )}

      {isUser ? (
        <p className="text-[15px] leading-relaxed text-ink whitespace-pre-wrap">{message.content}</p>
      ) : (
        <div className="text-[15px] leading-relaxed text-ink prose-chat">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents} skipHtml disallowedElements={["img"]}>
            {cleanModelMarkdown(message.content)}
          </ReactMarkdown>
        </div>
      )}

      {!isUser && (
        <p className="mt-3 font-mono text-[10px] text-ink/30 italic">{t("notDiagnosis")}</p>
      )}
    </div>
  );
}
