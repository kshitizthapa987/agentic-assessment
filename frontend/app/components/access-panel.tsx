"use client";

import { Check, Copy, KeyRound, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { api, saveAccessToken } from "@/lib/api";

export type AccessPrincipal = { actor: string; role: string };

const profiles = [
  {
    role: "requester",
    label: "Requester access",
    token: "ai-url-requester-demo",
    description: "Create and manage short links. Start, revise, retry, or cancel engineering workflows.",
  },
  {
    role: "reviewer",
    label: "Reviewer access",
    token: "ai-url-reviewer-demo",
    description: "Review evidence, approve or reject workflow checkpoints, and perform governed rollback.",
  },
] as const;

export default function AccessPanel({
  onClose,
  onAuthenticated,
}: {
  onClose: () => void;
  onAuthenticated: (principal: AccessPrincipal) => void;
}) {
  const [copied, setCopied] = useState<string | null>(null);
  const [busyRole, setBusyRole] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function signIn(role: (typeof profiles)[number]) {
    setBusyRole(role.role);
    setError(null);
    saveAccessToken(role.token);
    try {
      const principal = await api<AccessPrincipal>("/api/v1/auth/me");
      onAuthenticated(principal);
      onClose();
    } catch (requestError) {
      window.sessionStorage.removeItem("linkdesk_token");
      setError(requestError instanceof Error ? requestError.message : "Unable to sign in");
    } finally {
      setBusyRole(null);
    }
  }

  async function copyToken(token: string) {
    await navigator.clipboard.writeText(token);
    setCopied(token);
    window.setTimeout(() => setCopied(null), 1600);
  }

  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <section className="modal access-modal" onMouseDown={(event) => event.stopPropagation()}>
        <button type="button" className="modal-close" onClick={onClose} aria-label="Close access panel"><X size={18} /></button>
        <div className="access-heading">
          <span className="access-symbol"><KeyRound size={19} /></span>
          <div>
            <p className="eyebrow">AI URL Shortener</p>
            <h2>Choose your access role</h2>
          </div>
        </div>
        <p className="modal-subtitle">These credentials are local demonstration tokens. Choose a role to sign in immediately; no README lookup is required.</p>
        <div className="access-roles">
          {profiles.map((profile) => (
            <article className="access-role" key={profile.role}>
              <div className="access-role-top">
                <span className={`access-role-icon access-role-${profile.role}`}>
                  <ShieldCheck size={17} />
                </span>
                <div><strong>{profile.label}</strong><span>{profile.role === "requester" ? "Build and operate" : "Govern and approve"}</span></div>
              </div>
              <p>{profile.description}</p>
              <div className="token-row">
                <code>{profile.token}</code>
                <button type="button" onClick={() => void copyToken(profile.token)} aria-label={`Copy ${profile.label} token`}>
                  {copied === profile.token ? <Check size={14} /> : <Copy size={14} />}
                </button>
              </div>
              <button className="primary access-sign-in" disabled={busyRole !== null} onClick={() => void signIn(profile)}>
                {busyRole === profile.role ? "Signing in…" : `Use ${profile.role} access`}
              </button>
            </article>
          ))}
        </div>
        {error && <p className="access-error" role="alert">{error}</p>}
      </section>
    </div>
  );
}

