const nextConfig = {
  output: "standalone",

  async rewrites() {
    const apiBaseUrl = process.env.API_BASE_URL;

    if (!apiBaseUrl && process.env.NODE_ENV === "production") {
      throw new Error(
        "API_BASE_URL is required for production builds. Example: API_BASE_URL=https://tradingbox-api-satya.azurewebsites.net"
      );
    }

    const resolvedApiBaseUrl = apiBaseUrl || "http://127.0.0.1:8090";

    return [
      {
        source: "/search_stock",
        destination: `${resolvedApiBaseUrl}/search_stock`
      },
      {
        source: "/indicators",
        destination: `${resolvedApiBaseUrl}/indicators`
      },
      {
        source: "/market_news",
        destination: `${resolvedApiBaseUrl}/market_news`
      },
      {
        source: "/credits",
        destination: `${resolvedApiBaseUrl}/credits`
      },
      {
        source: "/sendmail",
        destination: `${resolvedApiBaseUrl}/sendmail`
      },
      {
        source: "/set_alert/",
        destination: `${resolvedApiBaseUrl}/set_alert/`
      },
      {
        source: "/alert-settings",
        destination: `${resolvedApiBaseUrl}/alert-settings`
      },
      {
        source: "/alerts",
        destination: `${resolvedApiBaseUrl}/alerts`
      },
      {
        source: "/use-credit",
        destination: `${resolvedApiBaseUrl}/use-credit`
      },
      {
        source: "/payment/:path*",
        destination: `${resolvedApiBaseUrl}/payment/:path*`
      },
      {
        source: "/purchase-credit",
        destination: `${resolvedApiBaseUrl}/purchase-credit`
      },
      {
        source: "/purchase-credits",
        destination: `${resolvedApiBaseUrl}/purchase-credits`
      },
      {
        source: "/purchase_credits",
        destination: `${resolvedApiBaseUrl}/purchase_credits`
      },
      {
        source: "/signal",
        destination: `${resolvedApiBaseUrl}/signal`
      },
      {
        source: "/signal/:path*",
        destination: `${resolvedApiBaseUrl}/signal/:path*`
      },
      {
        source: "/signals/:path*",
        destination: `${resolvedApiBaseUrl}/signals/:path*`
      },
      {
        source: "/fib_trade/:path*",
        destination: `${resolvedApiBaseUrl}/fib_trade/:path*`
      },
      {
        source: "/elliott/:path*",
        destination: `${resolvedApiBaseUrl}/elliott/:path*`
      },
      {
        source: "/volatility/:path*",
        destination: `${resolvedApiBaseUrl}/volatility/:path*`
      },
      {
        source: "/broker/:path*",
        destination: `${resolvedApiBaseUrl}/broker/:path*`
      },
      {
        source: "/market/:path*",
        destination: `${resolvedApiBaseUrl}/market/:path*`
      }
    ];
  }
};

export default nextConfig;



