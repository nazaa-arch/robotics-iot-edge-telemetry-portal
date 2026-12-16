import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Edge Telemetry & AI Agent Portal",
  description:
    "Multi-tenant SaaS portal connecting robotics and industrial IoT sensor streams to automated anomaly-detection agents.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
