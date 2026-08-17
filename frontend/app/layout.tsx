import type { Metadata } from "next";
import AppNavigation from "./components/AppNavigation";
import { CreditsProvider } from "./context/CreditsContext";
import "./globals.css";

export const metadata: Metadata = {
  title: "TradingBox",
  description: "Analyze stock signals, charts, and market news."
};

export default function RootLayout({
  children
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body suppressHydrationWarning>
        <CreditsProvider>
          <AppNavigation />
          {children}
        </CreditsProvider>
      </body>
    </html>
  );
}
