import type { Metadata } from "next";
import AppNavigation from "./components/AppNavigation";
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
        <AppNavigation />
        {children}
      </body>
    </html>
  );
}
