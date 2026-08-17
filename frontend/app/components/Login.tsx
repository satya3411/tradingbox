"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";

import { useCredits } from "../context/CreditsContext";
import { readJsonResponse } from "../utils/http";

type LoginResponse = {
  access_token: string;
  token_type: string;
};

export default function Login() {
  const router = useRouter();
  const { setAuthToken } = useCredits();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setMessage("");
    setIsSubmitting(true);

    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          username: username.trim(),
          password
        })
      });

      const data = await readJsonResponse<LoginResponse>(
        response,
        "Unable to login."
      );

      await setAuthToken(data.access_token, data.token_type);
      setPassword("");
      setMessage("Login successful.");
      router.push("/profile");
    } catch (caughtError) {
      setError(
        caughtError instanceof Error ? caughtError.message : "Unable to login."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="login-panel">
      <div className="header-block">
        <p className="eyebrow">TradingBox</p>
        <h1>Login</h1>
      </div>

      <form className="analysis-form" onSubmit={handleSubmit}>
        <label htmlFor="login-username">Username</label>
        <input
          autoComplete="username"
          id="login-username"
          onChange={(event) => setUsername(event.target.value)}
          placeholder="admin"
          required
          type="text"
          value={username}
        />

        <label htmlFor="login-password">Password</label>
        <input
          autoComplete="current-password"
          id="login-password"
          onChange={(event) => setPassword(event.target.value)}
          placeholder="Enter password"
          required
          type="password"
          value={password}
        />

        <button disabled={isSubmitting} type="submit">
          {isSubmitting ? "Logging in..." : "Login"}
        </button>
      </form>

      <div className="signup-cta">
        <span>Do not have an account?</span>
        <Link className="secondary-button signup-cta-button" href="/signup">
          Sign up
        </Link>
      </div>

      {error ? <div className="error-message">{error}</div> : null}
      {message ? <p className="credits-success">{message}</p> : null}
    </section>
  );
}