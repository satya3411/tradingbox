"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { useCredits } from "../../context/CreditsContext";
import { readJsonResponse } from "../../utils/http";

type AlertDeliverySettings = {
  status: "success";
  message: string;
  alert_email: string | null;
  alert_mobile: string | null;
  send_email: boolean;
  send_mobile: boolean;
};

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MOBILE_PATTERN = /^\+?\d{10,15}$/;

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
      <Link className="profile-sidebar-link" href="/profile">
        Send Email
      </Link>
      <Link className="profile-sidebar-link" href="/profile/credits">
        Credits
      </Link>
      <Link
        className="profile-sidebar-link profile-sidebar-link-active"
        href="/profile/alerts"
      >
        Alert Settings
      </Link>
      <Link className="profile-sidebar-link" href="/profile/broker">
        Broker Settings
      </Link>
    </aside>
  );
}

function normalizeMobile(value: string) {
  return value.replace(/[\s().-]/g, "").trim();
}

function AlertSettingsContent() {
  const router = useRouter();
  const { authToken, isLoading, role } = useCredits();
  const [alertEmail, setAlertEmail] = useState("");
  const [alertMobile, setAlertMobile] = useState("");
  const [sendEmail, setSendEmail] = useState(true);
  const [sendMobile, setSendMobile] = useState(false);
  const [fieldError, setFieldError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [isLoadingSettings, setIsLoadingSettings] = useState(false);

  async function loadAlertSettings() {
    if (!authToken) {
      return;
    }

    setIsLoadingSettings(true);
    setLoadError("");

    try {
      const response = await fetch("/alert-settings", {
        cache: "no-store",
        headers: buildAuthHeaders(authToken)
      });
      const payload = await readJsonResponse<AlertDeliverySettings>(
        response,
        "Unable to load alert settings."
      );

      setAlertEmail(payload.alert_email ?? "");
      setAlertMobile(payload.alert_mobile ?? "");
      setSendEmail(payload.send_email);
      setSendMobile(payload.send_mobile);
    } catch (caughtError) {
      setLoadError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to load alert settings."
      );
    } finally {
      setIsLoadingSettings(false);
    }
  }

  function validateForm() {
    const cleanedEmail = alertEmail.trim();
    const cleanedMobile = normalizeMobile(alertMobile);

    if (!sendEmail && !sendMobile) {
      return "Select at least one alert destination.";
    }

    if (sendEmail && !EMAIL_PATTERN.test(cleanedEmail)) {
      return "Enter a valid alert email address.";
    }

    if (sendMobile && !MOBILE_PATTERN.test(cleanedMobile)) {
      return "Enter a valid mobile number with 10 to 15 digits.";
    }

    return "";
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!authToken) {
      setFieldError("Login required to save alert settings.");
      return;
    }

    const validationMessage = validateForm();
    if (validationMessage) {
      setFieldError(validationMessage);
      setSuccessMessage("");
      return;
    }

    setIsSaving(true);
    setFieldError("");
    setLoadError("");
    setSuccessMessage("");

    try {
      const response = await fetch("/alert-settings", {
        body: JSON.stringify({
          alert_email: alertEmail.trim(),
          alert_mobile: normalizeMobile(alertMobile) || null,
          send_email: sendEmail,
          send_mobile: sendMobile
        }),
        headers: {
          ...buildAuthHeaders(authToken),
          "Content-Type": "application/json"
        },
        method: "POST"
      });
      const payload = await readJsonResponse<AlertDeliverySettings>(
        response,
        "Unable to save alert settings."
      );

      setAlertEmail(payload.alert_email ?? "");
      setAlertMobile(payload.alert_mobile ?? "");
      setSendEmail(payload.send_email);
      setSendMobile(payload.send_mobile);
      setSuccessMessage(payload.message);
    } catch (caughtError) {
      setFieldError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to save alert settings."
      );
    } finally {
      setIsSaving(false);
    }
  }

  useEffect(() => {
    if (!authToken && !isLoading && role === "guest") {
      router.replace("/login");
    }
  }, [authToken, isLoading, role, router]);

  useEffect(() => {
    void loadAlertSettings();
  }, [authToken]);

  if (!authToken && !isLoading && role === "guest") {
    return (
      <main className="page-shell">
        <section className="profile-layout">
          <div className="profile-content">
            <div className="header-block">
              <p className="eyebrow">Profile</p>
              <h1>Alert Settings</h1>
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
            <h1>Alert Settings</h1>
          </div>

          <section className="profile-credits-summary alert-settings-card">
            <div className="alert-settings-header">
              <div>
                <span className="metric-label">Alert delivery</span>
                <h2>Where should alerts be sent?</h2>
              </div>
              <button
                className="secondary-button"
                disabled={isLoadingSettings || isSaving}
                onClick={() => void loadAlertSettings()}
                type="button"
              >
                {isLoadingSettings ? "Refreshing" : "Refresh"}
              </button>
            </div>

            <form className="alert-settings-form" onSubmit={handleSubmit}>
              <div className="alert-channel-grid">
                <label className="alert-channel-card">
                  <input
                    checked={sendEmail}
                    onChange={(event) => setSendEmail(event.target.checked)}
                    type="checkbox"
                  />
                  <span>
                    <strong>Email alerts</strong>
                    <em>Send triggered alerts to the email below.</em>
                  </span>
                </label>

                <label className="alert-channel-card">
                  <input
                    checked={sendMobile}
                    onChange={(event) => setSendMobile(event.target.checked)}
                    type="checkbox"
                  />
                  <span>
                    <strong>Mobile alerts</strong>
                    <em>Use this mobile number for SMS or future WhatsApp delivery.</em>
                  </span>
                </label>
              </div>

              <div className="profile-mail-field-grid">
                <label htmlFor="alert-email">
                  <span className="metric-label">Alert email</span>
                  <input
                    autoComplete="email"
                    id="alert-email"
                    onChange={(event) => setAlertEmail(event.target.value)}
                    placeholder="alerts@example.com"
                    type="email"
                    value={alertEmail}
                  />
                </label>

                <label htmlFor="alert-mobile">
                  <span className="metric-label">Mobile number</span>
                  <input
                    autoComplete="tel"
                    id="alert-mobile"
                    inputMode="tel"
                    onChange={(event) => setAlertMobile(event.target.value)}
                    placeholder="+919876543210"
                    type="tel"
                    value={alertMobile}
                  />
                </label>
              </div>

              <div className="profile-credits-actions">
                <button disabled={isSaving || isLoadingSettings} type="submit">
                  {isSaving ? "Saving" : "Save Settings"}
                </button>
                <Link className="secondary-button profile-login-button" href="/marketwatch">
                  Back to MarketWatch
                </Link>
              </div>
            </form>

            <div className="mail-toast-region" aria-live="polite">
              {successMessage ? <p className="credits-success mail-toast">{successMessage}</p> : null}
              {fieldError ? <p className="credits-error mail-toast">{fieldError}</p> : null}
              {loadError ? <p className="credits-error mail-toast">{loadError}</p> : null}
            </div>
          </section>
        </div>
      </section>
    </main>
  );
}

export default function AlertSettingsPage() {
  return (
    <Suspense
      fallback={
        <main className="page-shell">
          <section className="profile-layout">
            <div className="profile-content">
              <div className="header-block">
                <p className="eyebrow">Profile</p>
                <h1>Alert Settings</h1>
              </div>
              <div className="profile-credits-summary">
                <strong>Loading alert settings</strong>
              </div>
            </div>
          </section>
        </main>
      }
    >
      <AlertSettingsContent />
    </Suspense>
  );
}