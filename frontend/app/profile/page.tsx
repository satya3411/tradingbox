"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { useCredits } from "../context/CreditsContext";
import { readJsonResponse } from "../utils/http";

type SendMailResponse = {
  status: "success";
  message: string;
  recipient: string;
  sender: string;
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function buildAuthHeaders(accessToken: string | null): Record<string, string> {
  if (!accessToken) {
    return {};
  }

  return { Authorization: `Bearer ${accessToken}` };
}

function ProfileSidebar() {
  return (
    <aside className="profile-sidebar" aria-label="Profile sections">
      <p className="metric-label">Profile</p>
      <Link
        className="profile-sidebar-link profile-sidebar-link-active"
        href="/profile"
      >
        Send Email
      </Link>
      <Link className="profile-sidebar-link" href="/profile/credits">
        Credits
      </Link>
      <Link className="profile-sidebar-link" href="/profile/alerts">
        Alert Settings
      </Link>
      <Link className="profile-sidebar-link" href="/profile/broker">
        Broker Settings
      </Link>
    </aside>
  );
}

export default function ProfilePage() {
  const router = useRouter();
  const { authToken, isLoading, role } = useCredits();
  const [recipient, setRecipient] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [sendError, setSendError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [isSending, setIsSending] = useState(false);

  useEffect(() => {
    if (!authToken && !isLoading && role === "guest") {
      router.replace("/login");
    }
  }, [authToken, isLoading, role, router]);

  function validateForm() {
    const cleanedRecipient = recipient.trim();
    const cleanedSubject = subject.trim();

    if (!cleanedRecipient || !cleanedSubject || !body.trim()) {
      return "Recipient, subject, and body are required.";
    }

    if (!EMAIL_PATTERN.test(cleanedRecipient)) {
      return "Enter a valid recipient email address.";
    }

    return "";
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!authToken) {
      setSendError("Login required to send email.");
      return;
    }

    const validationMessage = validateForm();
    if (validationMessage) {
      setFieldError(validationMessage);
      setSendError("");
      setSuccessMessage("");
      return;
    }

    setIsSending(true);
    setFieldError("");
    setSendError("");
    setSuccessMessage("");

    try {
      const response = await fetch("/sendmail", {
        body: JSON.stringify({
          recipient: recipient.trim(),
          subject: subject.trim(),
          body
        }),
        headers: {
          ...buildAuthHeaders(authToken),
          "Content-Type": "application/json"
        },
        method: "POST"
      });

      const payload = await readJsonResponse<SendMailResponse>(
        response,
        "Unable to send email."
      );

      setSuccessMessage(`${payload.message} Sent to ${payload.recipient}.`);
      setBody("");
    } catch (caughtError) {
      setSendError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to send email."
      );
    } finally {
      setIsSending(false);
    }
  }

  if (!authToken && !isLoading && role === "guest") {
    return (
      <main className="page-shell">
        <section className="profile-layout">
          <div className="profile-content">
            <div className="header-block">
              <p className="eyebrow">Profile</p>
              <h1>Send Email</h1>
            </div>
            <div className="profile-credits-summary">
              <strong>Redirecting to login</strong>
            </div>
          </div>
        </section>
      </main>
    );
  }

  return (
    <main className="page-shell">
      <section className="profile-layout">
        <ProfileSidebar />

        <div className="profile-content">
          <div className="header-block">
            <p className="eyebrow">Profile</p>
            <h1>Send Email</h1>
          </div>

          <section className="profile-mail-card">
            <div className="profile-mail-card-header">
              <div>
                <span className="metric-label">Gmail SMTP</span>
                <h2>Send Email</h2>
              </div>
              <Link className="profile-mail-secondary-link" href="/profile/credits">
                View Credits
              </Link>
            </div>

            <form className="profile-mail-form" onSubmit={handleSubmit}>
              <div className="profile-mail-field-grid">
                <label htmlFor="mail-recipient">
                  <span className="metric-label">Recipient</span>
                  <input
                    autoComplete="email"
                    id="mail-recipient"
                    onChange={(event) => setRecipient(event.target.value)}
                    placeholder="recipient@example.com"
                    required
                    type="email"
                    value={recipient}
                  />
                </label>

                <label htmlFor="mail-subject">
                  <span className="metric-label">Subject</span>
                  <input
                    id="mail-subject"
                    maxLength={180}
                    onChange={(event) => setSubject(event.target.value)}
                    placeholder="Email subject"
                    required
                    value={subject}
                  />
                </label>
              </div>

              <label htmlFor="mail-body">
                <span className="metric-label">Body</span>
                <textarea
                  id="mail-body"
                  onChange={(event) => setBody(event.target.value)}
                  placeholder="Write your message"
                  required
                  value={body}
                />
              </label>

              {fieldError ? <p className="credits-error mail-toast">{fieldError}</p> : null}

              <div className="profile-mail-actions">
                <button
                  className="mail-send-button"
                  disabled={isSending || isLoading}
                  type="submit"
                >
                  {isSending ? <span className="button-spinner" aria-hidden="true" /> : null}
                  {isSending ? "Sending" : "Send"}
                </button>
                <button
                  className="secondary-button mail-clear-button"
                  disabled={isSending}
                  onClick={() => {
                    setRecipient("");
                    setSubject("");
                    setBody("");
                    setFieldError("");
                    setSendError("");
                    setSuccessMessage("");
                  }}
                  type="button"
                >
                  Clear
                </button>
              </div>
            </form>

            <div className="mail-toast-region" aria-live="polite">
              {successMessage ? (
                <p className="credits-success mail-toast">{successMessage}</p>
              ) : null}
              {sendError ? <p className="credits-error mail-toast">{sendError}</p> : null}
            </div>
          </section>
        </div>
      </section>
    </main>
  );
}