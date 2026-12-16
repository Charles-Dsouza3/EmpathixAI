import { useEffect, useRef, useState } from "react";
import "./AuthModal.css";
import { useAuth } from "../hooks/useAuth";

export default function AuthModal({ open, onClose }) {
  return open ? <AccessDialog onClose={onClose} /> : null;
}

function AccessDialog({ onClose }) {
  const dialog = useRef(null);
  const [signup, setSignup] = useState(false);
  const [switched, setSwitched] = useState(false);
  const [email, setEmail] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const { signInWithGoogle, signUpWithEmail, signInWithEmail } = useAuth();
  const title = signup ? "Create account" : "Sign in";
  const field = "block mt-1 w-full rounded-sm border border-hairline bg-ink/[.03] px-3 py-2.5 focus:outline-mist";

  useEffect(() => {
    const el = dialog.current;
    el.showModal();
    return () => el.close();
  }, []);

  async function run(action) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await action();
      onClose();
    } catch (err) {
      setError({
        "auth/invalid-credential": "Check your email and password and try again.",
        "auth/email-already-in-use": "This email is already registered. Try signing in.",
        "auth/popup-closed-by-user": "Google sign-in was cancelled.",
        "auth/weak-password": "Choose a stronger password.",
      }[err.code] || "Couldn’t connect. Please try again.");
      setPending(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = data.get("password");
    if (signup && password !== data.get("confirm")) {
      setError("Passwords don’t match. Enter the same password twice.");
      return;
    }
    const authenticate = signup ? signUpWithEmail : signInWithEmail;
    run(() => authenticate(data.get("email").trim(), password));
  }

  return (
    <dialog ref={dialog} aria-labelledby="access-title" className="m-auto w-[min(92vw,48rem)] max-h-[92dvh] rounded-lg border border-hairline bg-paper text-ink shadow-xl backdrop:bg-black/45"
      onCancel={e => { e.preventDefault(); if (!pending) onClose(); }}>
      <div className={`auth-stage ${switched ? "has-switched" : ""}`}>
        {[false, true].map(right => (
          <div key={String(right)} aria-hidden={right !== signup}
            className={`auth-poster bg-ink text-paper ${right ? "poster-right" : ""}`}>
            <div className="poster-copy font-display">
              <span className="text-xl font-bold">EmpathixAI</span>
              <p className="hidden text-[2.6rem] font-semibold leading-tight md:block">
                {right ? <>Start your<br />health journal.</> : <>Pick up where<br />you left off.</>}
              </p>
              <svg viewBox="0 0 320 100" className="w-28 text-sage-light md:w-full" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M0 54H58Q67 34 76 54H104L114 68L128 6L142 93L153 54H180Q200 17 220 54H320"/>
              </svg>
            </div>
            <svg className="auth-wave" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <path d="M 72 0 C 87 14 103 28 94 49 C 87 67 76 79 84 100 H 102 V 0 Z" />
            </svg>
          </div>
        ))}
        <form key={String(signup)} onSubmit={submit} className={`auth-form relative space-y-4 p-6 md:p-9 ${signup ? "" : "md:col-start-2"}`}>
          <div className="flex items-center justify-between">
            <h2 id="access-title" className="font-display text-3xl font-semibold">{title}</h2>
            <button type="button" aria-label="Close" disabled={pending} onClick={onClose} className="size-10 rounded hover:bg-sage/10">✕</button>
          </div>
          <button type="button" disabled={pending} onClick={() => run(signInWithGoogle)}
            className="w-full rounded-sm border border-hairline py-2.5 text-sm font-medium hover:bg-sage/10">Continue with Google</button>
          <div className="flex items-center gap-3 font-mono text-xs text-ink/70"><hr className="grow border-hairline"/>or use email<hr className="grow border-hairline"/></div>
          <label className="block text-sm">Email address
            <input name="email" value={email} onChange={e => setEmail(e.target.value)} type="email" required autoComplete="email" className={field} />
          </label>
          <label className="block text-sm">Password
            <input key={String(signup)} name="password" type="password" required minLength={signup ? 6 : undefined}
              placeholder={signup ? "At least 6 characters" : undefined}
              autoComplete={signup ? "new-password" : "current-password"} className={field} />
          </label>
          {signup && <label className="block text-sm">Confirm password
            <input name="confirm" type="password" required autoComplete="new-password" className={field} />
          </label>}
          {error && <p role="alert" className="text-sm text-pulse">{error}</p>}
          <button disabled={pending} className="stamp-btn w-full rounded-sm bg-sage-dark py-3 font-mono text-xs uppercase tracking-wide text-paper hover:bg-ink disabled:opacity-60">
            {pending ? "Please wait…" : title}
          </button>
          <p className="text-center text-sm">{signup ? "Already registered?" : "New here?"}{" "}
            <button type="button" disabled={pending} className="font-semibold text-sage-dark underline underline-offset-4"
              onClick={() => { setSwitched(true); setSignup(!signup); setError(""); }}>{signup ? "Sign in" : "Create account"}</button>
          </p>
        </form>
      </div>
    </dialog>
  );
}
