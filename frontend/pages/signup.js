import { useRouter } from "next/router";
import React, { useState } from "react";

import { useAuth } from "../context/AuthContext";

const initialFormData = {
  username: "",
  email: "",
  password: ""
};

const initialErrors = {
  username: "",
  email: "",
  password: ""
};

const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function getErrorMessage(payload) {
  if (!payload || typeof payload !== "object") {
    return "Signup failed. Please try again.";
  }

  if (typeof payload.detail === "string") {
    return payload.detail;
  }

  if (Array.isArray(payload.detail)) {
    return payload.detail
      .map((item) => item.msg || item.message || JSON.stringify(item))
      .join("\n");
  }

  if (typeof payload.message === "string") {
    return payload.message;
  }

  return "Signup failed. Please try again.";
}

function validateForm(formData) {
  const nextErrors = { ...initialErrors };
  const username = formData.username.trim();
  const email = formData.email.trim();

  if (!username) {
    nextErrors.username = "Username is required.";
  }

  if (!email) {
    nextErrors.email = "Email is required.";
  } else if (!emailPattern.test(email)) {
    nextErrors.email = "Enter a valid email address.";
  }

  if (!formData.password) {
    nextErrors.password = "Password is required.";
  } else if (formData.password.length < 8) {
    nextErrors.password = "Password must be at least 8 characters.";
  }

  return nextErrors;
}

function hasErrors(errors) {
  return Object.values(errors).some(Boolean);
}

function inputClass(hasError) {
  return [
    "h-12 w-full rounded-lg border bg-white px-4 text-base text-slate-950 shadow-sm outline-none transition",
    "placeholder:text-slate-400 focus:ring-4 sm:text-sm",
    hasError
      ? "border-red-300 focus:border-red-500 focus:ring-red-100"
      : "border-slate-300 focus:border-blue-600 focus:ring-blue-100"
  ].join(" ");
}

export default function Signup() {
  const router = useRouter();
  const { saveUser } = useAuth();
  const [formData, setFormData] = useState(initialFormData);
  const [errors, setErrors] = useState(initialErrors);
  const [isSubmitting, setIsSubmitting] = useState(false);

  function handleChange(event) {
    const { name, value } = event.target;

    setFormData((currentFormData) => ({
      ...currentFormData,
      [name]: value
    }));
    setErrors((currentErrors) => ({
      ...currentErrors,
      [name]: ""
    }));
  }

  async function handleSignup(event) {
    event.preventDefault();

    const validationErrors = validateForm(formData);
    setErrors(validationErrors);

    if (hasErrors(validationErrors)) {
      return;
    }

    setIsSubmitting(true);

    try {
      const response = await fetch("/signup", {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          username: formData.username.trim(),
          email: formData.email.trim(),
          password: formData.password
        })
      });
      const payload = await response.json().catch(() => null);

      if (!response.ok) {
        throw new Error(getErrorMessage(payload));
      }

      saveUser({
        id: payload.id,
        username: payload.username
      });
      alert(`Signup successful. Welcome, ${payload.username}.`);
      setFormData(initialFormData);
      setErrors(initialErrors);
      await router.push("/stock-analyzer");
    } catch (error) {
      alert(error instanceof Error ? error.message : "Signup failed. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-8 text-slate-950 sm:px-6 lg:px-8">
      <section className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="mb-7">
          <p className="mb-2 text-xs font-bold uppercase tracking-normal text-blue-600">
            TradingBox
          </p>
          <h1 className="text-3xl font-bold leading-tight text-slate-950 sm:text-4xl">
            Create account
          </h1>
          <p className="mt-3 text-sm leading-6 text-slate-600">
            Sign up to save your profile and manage purchased credits.
          </p>
        </div>

        <form className="grid gap-4" noValidate onSubmit={handleSignup}>
          <div className="grid gap-2">
            <label className="text-sm font-bold text-slate-600" htmlFor="username">
              Username
            </label>
            <input
              aria-describedby={errors.username ? "username-error" : undefined}
              aria-invalid={Boolean(errors.username)}
              autoComplete="username"
              className={inputClass(Boolean(errors.username))}
              id="username"
              name="username"
              onChange={handleChange}
              placeholder="satya"
              required
              type="text"
              value={formData.username}
            />
            {errors.username ? (
              <p className="text-sm font-semibold leading-5 text-red-700" id="username-error">
                {errors.username}
              </p>
            ) : null}
          </div>

          <div className="grid gap-2">
            <label className="text-sm font-bold text-slate-600" htmlFor="email">
              Email
            </label>
            <input
              aria-describedby={errors.email ? "email-error" : undefined}
              aria-invalid={Boolean(errors.email)}
              autoComplete="email"
              className={inputClass(Boolean(errors.email))}
              id="email"
              name="email"
              onChange={handleChange}
              placeholder="satya@example.com"
              required
              type="email"
              value={formData.email}
            />
            {errors.email ? (
              <p className="text-sm font-semibold leading-5 text-red-700" id="email-error">
                {errors.email}
              </p>
            ) : null}
          </div>

          <div className="grid gap-2">
            <label className="text-sm font-bold text-slate-600" htmlFor="password">
              Password
            </label>
            <input
              aria-describedby={errors.password ? "password-error" : undefined}
              aria-invalid={Boolean(errors.password)}
              autoComplete="new-password"
              className={inputClass(Boolean(errors.password))}
              id="password"
              minLength={8}
              name="password"
              onChange={handleChange}
              placeholder="At least 8 characters"
              required
              type="password"
              value={formData.password}
            />
            {errors.password ? (
              <p className="text-sm font-semibold leading-5 text-red-700" id="password-error">
                {errors.password}
              </p>
            ) : null}
          </div>

          <button
            className="mt-2 h-12 w-full rounded-lg bg-blue-600 px-4 text-base font-bold text-white shadow-sm transition hover:bg-blue-700 focus:outline-none focus:ring-4 focus:ring-blue-100 disabled:cursor-wait disabled:opacity-70 sm:text-sm"
            disabled={isSubmitting}
            type="submit"
          >
            {isSubmitting ? "Signing up..." : "Sign up"}
          </button>
        </form>
      </section>
    </main>
  );
}