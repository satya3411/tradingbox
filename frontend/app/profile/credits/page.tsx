"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { useCredits } from "../../context/CreditsContext";

function ProfileCreditsContent() {
  const router = useRouter();
  const {
    authToken,
    credits,
    creditsAvailable,
    error,
    isLoading,
    isPurchasing,
    lastPurchase,
    purchaseCredits,
    refreshCredits,
    role
  } = useCredits();
  const [purchaseAmount, setPurchaseAmount] = useState(100);

  const freeLimit = credits.free_limit ?? credits.free_daily_credits ?? 10;
  const usedToday = credits.credits_used_today ?? credits.credits_used ?? 0;
  const paidCredits = credits.paid_credits ?? 0;
  const paidAmount = credits.amount_due ?? paidCredits;
  const progressValue =
    freeLimit > 0 ? Math.min(100, (usedToday / freeLimit) * 100) : 0;

  useEffect(() => {
    if (!authToken && !isLoading && role === "guest") {
      router.replace("/login");
    }
  }, [authToken, isLoading, role, router]);


  if (!authToken && !isLoading && role === "guest") {
    return (
      <main className="page-shell">
        <section className="profile-layout">
          <div className="profile-content">
            <div className="header-block">
              <p className="eyebrow">Profile</p>
              <h1>Credits</h1>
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
        <aside className="profile-sidebar" aria-label="Profile sections">
          <p className="metric-label">Profile</p>
          <Link className="profile-sidebar-link" href="/profile">
            Send Email
          </Link>
          <Link
            className="profile-sidebar-link profile-sidebar-link-active"
            href="/profile/credits"
          >
            Credits
          </Link>
          <Link className="profile-sidebar-link" href="/profile/alerts">
            Alert Settings
          </Link>
          <Link className="profile-sidebar-link" href="/profile/broker">
            Broker Settings
          </Link>
        </aside>

        <div className="profile-content">
          <div className="header-block">
            <p className="eyebrow">Profile</p>
            <h1>Credits</h1>
          </div>

          <div className="profile-credits-summary">
            <div>
              <span className="metric-label">Current balance</span>
              <strong>
                {isLoading ? "Loading credits" : `${creditsAvailable} credits`}
              </strong>
            </div>

            <div>
              <span className="metric-label">Daily usage</span>
              <strong>{`Credits used today: ${usedToday}/${freeLimit}`}</strong>
            </div>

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

            <div className="profile-credits-paid">
              <span className="metric-label">Billing</span>
              <strong>Paid credits: &#8377;{paidAmount}</strong>
            </div>

            {lastPurchase ? (
              <p className="credits-success">{lastPurchase.message}</p>
            ) : null}
            {error ? <p className="credits-error">{error}</p> : null}

            <div className="profile-credits-actions">
              {role === "user" ? (
                <>
                  <label className="purchase-credit-control">
                    <span className="metric-label">Amount</span>
                    <input
                      min={1}
                      onChange={(event) =>
                        setPurchaseAmount(
                          Math.max(1, Number.parseInt(event.target.value || "1", 10))
                        )
                      }
                      type="number"
                      value={purchaseAmount}
                    />
                    <button
                      disabled={isPurchasing}
                      onClick={() => void purchaseCredits(purchaseAmount)}
                      type="button"
                    >
                      {isPurchasing ? "Processing" : "Purchase Credits"}
                    </button>
                  </label>
                </>
              ) : (
                <Link className="secondary-button profile-login-button" href="/login">
                  Login to purchase credits
                </Link>
              )}
              <button
                className="secondary-button"
                disabled={isLoading}
                onClick={() => void refreshCredits()}
                type="button"
              >
                Refresh
              </button>
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}

export default function ProfileCreditsPage() {
  return (
    <Suspense
      fallback={
        <main className="page-shell">
          <section className="profile-layout">
            <div className="profile-content">
              <div className="header-block">
                <p className="eyebrow">Profile</p>
                <h1>Credits</h1>
              </div>
              <div className="profile-credits-summary">
                <strong>Loading credits</strong>
              </div>
            </div>
          </section>
        </main>
      }
    >
      <ProfileCreditsContent />
    </Suspense>
  );
}