import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Agentic Coding Control Plane",
  description:
    "Approved spec + repo → AI implementation run → live cockpit → approval → working code",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi">
      <body>
        <header className="topbar">
          <div className="topbar-row">
            <Link href="/" style={{ textDecoration: "none" }}>
              <div className="brand">
                Agentic Coding Control Plane{" "}
                <span>spec vào · working code ra · human duyệt</span>
              </div>
            </Link>
            <span className="spacer" />
            <Link className="btn" href="/compare">
              So sánh run
            </Link>
            <Link className="btn primary" href="/">
              Run mới
            </Link>
          </div>
        </header>
        <main className="shell">
          <Providers>{children}</Providers>
        </main>
      </body>
    </html>
  );
}
