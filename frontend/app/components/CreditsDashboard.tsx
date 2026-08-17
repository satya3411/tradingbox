"use client";

import Link from "next/link";

import { useCredits } from "../context/CreditsContext";

export default function CreditsDashboard() {
  const {
    credits,
    error,
    freeCreditsExhausted,
    isLoading,
    isPurchasing,
    lastCreditStatus,
    lastPurchase,
    purchaseCredits,
    role
  } = useCredits();
  const freeLimit = credits.free_limit ?? credits.free_daily_credits ?? 10;
  const usedToday = credits.credits_used_today ?? credits.credits_used ?? 0;
  const paidAmount = credits.amount_due ?? 0;
  const progressValue =
    freeLimit > 0 ? Math.min(100, (usedToday / freeLimit) * 100) : 0;

  return (
    <aside className="credits-dashboard" aria-label="Credit usage">
      <div className="credits-dashboard-header">
        <span className="metric-label">Credits</span>
        <strong>
          {role === "user"
            ? `${credits.credits} available`
            : isLoading
            ? "Loading"
            : `Credits used today: ${usedToday}/${freeLimit}`}
        </strong>
      </div>

      {role === "guest" ? (
        <div
          aria-label={`Credits used today: ${usedToday} of ${freeLimit}`}
          aria-valuemax={freeLimit}
          aria-valuemin={0}
          aria-valuenow={Math.min(usedToday, freeLimit)}
          className="credits-progress"
          role="progressbar"
        >
          <span style={{ width: `${progressValue}%` }} />
        </div>
      ) : null}

      {credits && paidAmount > 0 ? (
        <p className="credits-paid">Paid credits: &#8377;{paidAmount}</p>
      ) : null}

      {freeCreditsExhausted && role === "guest" ? (
        <p className="credits-alert">Free credits exhausted for today.</p>
      ) : null}

      {lastCreditStatus ? (
        <p className="credits-success">{lastCreditStatus}</p>
      ) : null}

      {lastPurchase ? (
        <p className="credits-success">{lastPurchase.message}</p>
      ) : null}

      {error ? <p className="credits-error">{error}</p> : null}

      {role === "user" ? (
        <button
          className="credits-purchase-button"
          disabled={isPurchasing}
          onClick={() => void purchaseCredits(100)}
          type="button"
        >
          {isPurchasing ? "Processing" : "Purchase Credits"}
        </button>
      ) : (
        <Link className="credits-login-link" href="/login">
          Login to purchase credits
        </Link>
      )}
    </aside>
  );
}