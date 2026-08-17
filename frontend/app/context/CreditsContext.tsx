"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState
} from "react";
import type { ReactNode } from "react";
import { useRouter } from "next/navigation";

import { readJsonResponse } from "../utils/http";

export type CreditRole = "guest" | "user";

export type CreditInfo = {
  role: CreditRole;
  credits: number;
  user_id?: string;
  credits_used?: number;
  credits_used_today?: number;
  free_daily_credits?: number;
  free_limit?: number;
  remaining_free_credits?: number;
  paid_credits?: number;
  amount_due?: number;
  currency?: string;
  last_reset?: string;
};

type PurchaseCreditsResponse = {
  status: "success";
  user_id: number;
  username: string;
  credits: number;
  purchased_credits: number;
  message: string;
};

type AnalyzerName = "market_analyzer" | "stock_analyzer";

type UseCreditResponse = CreditInfo & {
  analyzer: AnalyzerName;
  charge: {
    status: string;
    amount: number;
    currency: string;
    message: string;
  };
  charge_amount: number;
  charge_required: boolean;
  credits_charged: number;
  status: string;
};

type CreditsContextValue = {
  authToken: string | null;
  credits: CreditInfo;
  creditsAvailable: number;
  error: string;
  freeCreditsExhausted: boolean;
  isLoading: boolean;
  isPurchasing: boolean;
  isUsingCredit: boolean;
  lastCreditStatus: string;
  lastPurchase: PurchaseCreditsResponse | null;
  logout: () => void;
  purchaseCredits: (creditsToBuy?: number) => Promise<PurchaseCreditsResponse | null>;
  refreshCredits: (tokenOverride?: string | null) => Promise<void>;
  role: CreditRole;
  setAuthToken: (accessToken: string, tokenType?: string) => Promise<void>;
  useCredit: (analyzer: AnalyzerName) => Promise<UseCreditResponse>;
  updateFromCreditUsage: (creditUsage?: CreditInfo | null) => void;
  userId: string;
};

const DEFAULT_USER_ID = "demo-user";
const DEFAULT_CREDITS: CreditInfo = {
  role: "guest",
  credits: 0,
  credits_used: 0,
  credits_used_today: 0,
  free_daily_credits: 10,
  free_limit: 10,
  remaining_free_credits: 10,
  paid_credits: 0,
  amount_due: 0,
  currency: "INR",
  last_reset: ""
};
const CreditsContext = createContext<CreditsContextValue | null>(null);

function getStoredToken() {
  if (typeof window === "undefined") {
    return null;
  }

  return localStorage.getItem("access_token");
}

function buildAuthHeaders(accessToken: string | null): Record<string, string> {
  if (!accessToken) {
    return {};
  }

  return { Authorization: `Bearer ${accessToken}` };
}

function normalizeCredits(payload: Partial<CreditInfo> | null): CreditInfo {
  const role = payload?.role ?? "guest";
  const creditsAvailable = payload?.credits ?? 0;
  const freeLimit = payload?.free_limit ?? payload?.free_daily_credits ?? 10;
  const usedToday = payload?.credits_used_today ?? payload?.credits_used ?? 0;

  return {
    ...DEFAULT_CREDITS,
    ...payload,
    role,
    credits: creditsAvailable,
    free_daily_credits: freeLimit,
    free_limit: freeLimit,
    credits_used: usedToday,
    credits_used_today: usedToday,
    remaining_free_credits:
      payload?.remaining_free_credits ?? Math.max(0, freeLimit - usedToday),
    paid_credits:
      payload?.paid_credits ?? (role === "user" ? creditsAvailable : 0),
    amount_due: payload?.amount_due ?? 0,
    currency: payload?.currency ?? "INR"
  };
}

export function CreditsProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [authToken, setAuthTokenState] = useState<string | null>(getStoredToken);
  const [credits, setCredits] = useState<CreditInfo>(DEFAULT_CREDITS);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isPurchasing, setIsPurchasing] = useState(false);
  const [isUsingCredit, setIsUsingCredit] = useState(false);
  const [lastCreditStatus, setLastCreditStatus] = useState("");
  const [lastPurchase, setLastPurchase] = useState<PurchaseCreditsResponse | null>(
    null
  );
  const [userId] = useState(DEFAULT_USER_ID);

  const refreshCredits = useCallback(
    async (tokenOverride?: string | null) => {
      const effectiveToken = tokenOverride === undefined ? authToken : tokenOverride;
      setIsLoading(true);
      setError("");

      try {
        const response = await fetch("/credits", {
          cache: "no-store",
          headers: buildAuthHeaders(effectiveToken)
        });

        if (response.status === 401) {
          localStorage.removeItem("access_token");
          localStorage.removeItem("token_type");
          setAuthTokenState(null);
          setCredits(DEFAULT_CREDITS);
          setError("Session expired. Continuing as guest.");
          return;
        }

        const payload = await readJsonResponse<Partial<CreditInfo>>(
          response,
          "Unable to load credits."
        );

        setCredits(normalizeCredits(payload));
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load credits.";
        setError(message);
      } finally {
        setIsLoading(false);
      }
    },
    [authToken]
  );

  const setAuthToken = useCallback(
    async (accessToken: string, tokenType = "bearer") => {
      localStorage.setItem("access_token", accessToken);
      localStorage.setItem("token_type", tokenType);
      setAuthTokenState(accessToken);
      await refreshCredits(accessToken);
    },
    [refreshCredits]
  );

  const logout = useCallback(() => {
    localStorage.removeItem("access_token");
    localStorage.removeItem("token_type");
    localStorage.removeItem("tradingbox_user");
    setAuthTokenState(null);
    setCredits(DEFAULT_CREDITS);
    setError("");
    setLastCreditStatus("");
    setLastPurchase(null);
    router.push("/login");
  }, [router]);

  const updateFromCreditUsage = useCallback((creditUsage?: CreditInfo | null) => {
    if (creditUsage) {
      setCredits(normalizeCredits(creditUsage));
    }
  }, []);

  const useCredit = useCallback(
    async (analyzer: AnalyzerName) => {
      setIsUsingCredit(true);
      setError("");
      setLastCreditStatus("");

      try {
        const response = await fetch("/use-credit", {
          body: JSON.stringify({
            analyzer,
            credits: 1,
            user_id: userId
          }),
          headers: {
            "Content-Type": "application/json"
          },
          method: "POST"
        });
        const payload = await readJsonResponse<UseCreditResponse>(
          response,
          "Unable to use credit."
        );

        setCredits((currentCredits) =>
          normalizeCredits({
            ...currentCredits,
            ...payload,
            role: currentCredits.role,
            credits: currentCredits.credits
          })
        );
        setLastCreditStatus(payload.status);
        return payload;
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to use credit.";
        setError(message);
        throw caughtError;
      } finally {
        setIsUsingCredit(false);
      }
    },
    [userId]
  );

  const purchaseCredits = useCallback(
    async (creditsToBuy = 100) => {
      const effectiveToken = authToken ?? getStoredToken();
      setIsPurchasing(true);
      setError("");
      setLastPurchase(null);

      if (!effectiveToken) {
        setError("Login required to purchase credits.");
        setIsPurchasing(false);
        return null;
      }

      try {
        const response = await fetch("/purchase_credits", {
          body: JSON.stringify({
            amount: creditsToBuy
          }),
          headers: {
            ...buildAuthHeaders(effectiveToken),
            "Content-Type": "application/json"
          },
          method: "POST"
        });

        if (response.status === 401) {
          localStorage.removeItem("access_token");
          localStorage.removeItem("token_type");
          setAuthTokenState(null);
          setCredits(DEFAULT_CREDITS);
          setError("Session expired. Login again to purchase credits.");
          return null;
        }

        const payload = await readJsonResponse<PurchaseCreditsResponse>(
          response,
          "Unable to purchase credits."
        );
        const enrichedPayload = {
          ...payload,
          purchased_credits: creditsToBuy,
          message: `${creditsToBuy} credits purchased.`
        };

        setLastPurchase(enrichedPayload);
        setCredits((currentCredits) =>
          normalizeCredits({
            ...currentCredits,
            role: "user",
            credits: payload.credits,
            paid_credits: payload.credits
          })
        );
        return enrichedPayload;
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to purchase credits.";
        setError(message);
        return null;
      } finally {
        setIsPurchasing(false);
      }
    },
    [authToken]
  );

  useEffect(() => {
    void refreshCredits();
  }, [refreshCredits]);

  const value = useMemo<CreditsContextValue>(
    () => ({
      authToken,
      credits,
      creditsAvailable: credits.credits,
      error,
      freeCreditsExhausted: (credits.remaining_free_credits ?? 1) <= 0,
      isLoading,
      isPurchasing,
      isUsingCredit,
      lastCreditStatus,
      lastPurchase,
      logout,
      purchaseCredits,
      refreshCredits,
      role: credits.role,
      setAuthToken,
      useCredit,
      updateFromCreditUsage,
      userId
    }),
    [
      authToken,
      credits,
      error,
      isLoading,
      isPurchasing,
      isUsingCredit,
      lastCreditStatus,
      lastPurchase,
      logout,
      purchaseCredits,
      refreshCredits,
      setAuthToken,
      useCredit,
      updateFromCreditUsage,
      userId
    ]
  );

  return (
    <CreditsContext.Provider value={value}>{children}</CreditsContext.Provider>
  );
}

export function useCredits() {
  const value = useContext(CreditsContext);

  if (!value) {
    throw new Error("useCredits must be used inside CreditsProvider");
  }

  return value;
}