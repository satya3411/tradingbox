const nextConfig = {
  output: "standalone",

  async rewrites() {
    const apiBaseUrl = process.env.API_BASE_URL;

    if (!apiBaseUrl && process.env.NODE_ENV === "production") {
      throw new Error(
        "API_BASE_URL is required for production builds. Example: API_BASE_URL=https://tradingbox-api-satya.azurewebsites.net"
      );
    }

    const resolvedApiBaseUrl = apiBaseUrl || "http://127.0.0.1:8000";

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
        source: "/signal",
        destination: `${resolvedApiBaseUrl}/signal`
      },
      {
        source: "/signal/:path*",
        destination: `${resolvedApiBaseUrl}/signal/:path*`
      },
      {
        source: "/market/:path*",
        destination: `${resolvedApiBaseUrl}/market/:path*`
      }
    ];
  }
};

export default nextConfig;
