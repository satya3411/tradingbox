import React, { createContext, useContext, useMemo, useState } from "react";

const AuthContext = createContext(null);

function readStoredUser() {
  if (typeof window === "undefined") {
    return null;
  }

  const rawUser = window.localStorage.getItem("tradingbox_user");
  if (!rawUser) {
    return null;
  }

  try {
    return JSON.parse(rawUser);
  } catch {
    window.localStorage.removeItem("tradingbox_user");
    return null;
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(readStoredUser);

  function saveUser(nextUser) {
    setUser(nextUser);
    if (typeof window !== "undefined") {
      window.localStorage.setItem("tradingbox_user", JSON.stringify(nextUser));
    }
  }

  function clearUser() {
    setUser(null);
    if (typeof window !== "undefined") {
      window.localStorage.removeItem("tradingbox_user");
      window.localStorage.removeItem("access_token");
      window.localStorage.removeItem("token_type");
    }
  }

  const value = useMemo(
    () => ({
      clearUser,
      logout: clearUser,
      saveUser,
      user
    }),
    [user]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);

  if (!value) {
    throw new Error("useAuth must be used inside AuthProvider");
  }

  return value;
}