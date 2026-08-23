"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { useCredits } from "../../context/CreditsContext";
import { readJsonResponse } from "../../utils/http";

type BrokerSettingsStatus = {
  provider: string;
  authenticated_username: string;
  api_key_configured: boolean;
  broker_user_id?: string | null;
  access_token_configured: boolean;
  access_token_source: "user_login" | "environment" | "missing";
  endpoint?: string | null;
  rest_base_url?: string | null;
};

type BrokerLoginResponse = {
  status: "success";
  message: string;
  provider: string;
  broker_user_id: string;
  access_token_configured: boolean;
  access_token_source: "user_login";
  authenticated_username: string;
};

function buildAuthHeaders(accessToken: string | null): Record<string, string> {
  if (!accessToken) {
    return {};
  }

  return { Authorization: `Bearer ${accessToken}` };
}

function StatusBadge({ ready }: { ready: boolean }) {
  return (
    <span className={ready ? "broker-status-ok" : "broker-status-missing"}>
      {ready ? "Ready" : "Missing"}
    </span>
  );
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
      <Link className="profile-sidebar-link" href="/profile/alerts">
        Alert Settings
      </Link>
      <Link
        className="profile-sidebar-link profile-sidebar-link-active"
        href="/profile/broker"
      >
        Broker Settings
      </Link>
    </aside>
  );
}

function BrokerSettingsContent() {
  const router = useRouter();
  const { authToken, isLoading, role } = useCredits();
  const [brokerUserId, setBrokerUserId] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [status, setStatus] = useState<BrokerSettingsStatus | null>(null);
  const [result, setResult] = useState<BrokerLoginResponse | null>(null);
  const [error, setError] = useState("");
  const [isStatusLoading, setIsStatusLoading] = useState(false);
  const [isLoggingIn, setIsLoggingIn] = useState(false);

  async function loadBrokerStatus() {
    if (!authToken) {
      return;
    }

    setIsStatusLoading(true);
    setError("");

    try {
      const response = await fetch("/broker/settings/status", {
        cache: "no-store",
        headers: buildAuthHeaders(authToken)
      });
      const payload = await readJsonResponse<BrokerSettingsStatus>(
        response,
        "Unable to load broker settings."
      );

      setStatus(payload);
      if (payload.broker_user_id) {
        setBrokerUserId(payload.broker_user_id);
      }
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to load broker settings."
      );
    } finally {
      setIsStatusLoading(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!authToken) {
      setError("Login required to connect broker account.");
      return;
    }

    const cleanedBrokerUserId = brokerUserId.trim();
    const cleanedTotp = totp.trim();
    if (!cleanedBrokerUserId || !password || !cleanedTotp) {
      setError("Broker user id, password, and TOTP are required.");
      return;
    }
    if (!/^\d{6}$/.test(cleanedTotp)) {
      setError("TOTP must be a 6 digit code.");
      return;
    }

    setIsLoggingIn(true);
    setError("");
    setResult(null);

    try {
      const response = await fetch("/broker/settings/login", {
        body: JSON.stringify({
          user_id: cleanedBrokerUserId,
          password,
          verification_method: "totp",
          totp: cleanedTotp
        }),
        headers: {
          ...buildAuthHeaders(authToken),
          "Content-Type": "application/json"
        },
        method: "POST"
      });
      const payload = await readJsonResponse<BrokerLoginResponse>(
        response,
        "Unable to login to broker."
      );

      setResult(payload);
      setPassword("");
      setTotp("");
      await loadBrokerStatus();
    } catch (caughtError) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to login to broker."
      );
    } finally {
      setIsLoggingIn(false);
    }
  }

  useEffect(() => {
    if (!authToken && !isLoading && role === "guest") {
      router.replace("/login");
    }
  }, [authToken, isLoading, role, router]);

  useEffect(() => {
    void loadBrokerStatus();
  }, [authToken]);

  if (!authToken && !isLoading && role === "guest") {
    return (
      <main className="page-shell">
        <section className="profile-layout">
          <div className="profile-content">
            <div className="header-block">
              <p className="eyebrow">Profile</p>
              <h1>Broker Settings</h1>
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
            <h1>Broker Settings</h1>
          </div>

          <section className="profile-credits-summary broker-settings-card">
            <div className="broker-settings-status-grid" aria-label="Broker configuration status">
              <div className="broker-status-item">
                <span className="metric-label">API key</span>
                <StatusBadge ready={Boolean(status?.api_key_configured)} />
              </div>
              <div className="broker-status-item">
                <span className="metric-label">Stored access token</span>
                <StatusBadge ready={Boolean(status?.access_token_configured)} />
              </div>
              <div className="broker-status-item">
                <span className="metric-label">Broker user</span>
                <StatusBadge ready={Boolean(status?.broker_user_id)} />
              </div>
            </div>

            <form className="broker-settings-form" onSubmit={handleSubmit}>
              <label htmlFor="broker-user-id">
                <span className="metric-label">Broker user id</span>
                <input
                  autoComplete="username"
                  id="broker-user-id"
                  onChange={(event) => setBrokerUserId(event.target.value)}
                  placeholder="Enter your mStock user id"
                  required
                  value={brokerUserId}
                />
              </label>

              <label htmlFor="broker-password">
                <span className="metric-label">Broker password</span>
                <input
                  autoComplete="current-password"
                  id="broker-password"
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Enter your broker password"
                  required
                  type="password"
                  value={password}
                />
              </label>

              <label htmlFor="broker-totp">
                <span className="metric-label">Current TOTP</span>
                <input
                  autoComplete="one-time-code"
                  id="broker-totp"
                  inputMode="numeric"
                  maxLength={6}
                  onChange={(event) => setTotp(event.target.value.replace(/\D/g, ""))}
                  placeholder="6 digit TOTP"
                  required
                  value={totp}
                />
              </label>

              <div className="profile-credits-actions">
                <button disabled={isLoggingIn || isStatusLoading} type="submit">
                  {isLoggingIn ? "Logging in" : "Login Broker"}
                </button>
                <button
                  className="secondary-button"
                  disabled={isStatusLoading}
                  onClick={() => void loadBrokerStatus()}
                  type="button"
                >
                  Refresh Status
                </button>
              </div>
            </form>

            {result ? (
              <div className="broker-validation-result broker-validation-success">
                <strong>{result.message}</strong>
                <span>Provider: {result.provider}</span>
                <span>Access token source: stored after login</span>
              </div>
            ) : null}

            {error ? <p className="credits-error">{error}</p> : null}
          </section>
        </div>
      </section>
    </main>
  );
}

export default function BrokerSettingsPage() {
  return (
    <Suspense
      fallback={
        <main className="page-shell">
          <section className="profile-layout">
            <div className="profile-content">
              <div className="header-block">
                <p className="eyebrow">Profile</p>
                <h1>Broker Settings</h1>
              </div>
              <div className="profile-credits-summary">
                <strong>Loading broker settings</strong>
              </div>
            </div>
          </section>
        </main>
      }
    >
      <BrokerSettingsContent />
    </Suspense>
  );
}