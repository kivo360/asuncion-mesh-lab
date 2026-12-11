import type { Metadata } from "next";
import { IBM_Plex_Sans, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const plexSans = IBM_Plex_Sans({
  weight: ["400", "500", "600", "700"],
  subsets: ["latin"],
  variable: "--font-plex-sans",
});

const jetbrainsMono = JetBrains_Mono({
  weight: ["400", "500", "600"],
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
});

export const metadata: Metadata = {
  title: "Asunción Mesh Lab",
  description: "Urban digital twin & community wireless network planner",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className={`${plexSans.variable} ${jetbrainsMono.variable} font-sans antialiased`}>
        <script
          dangerouslySetInnerHTML={{
            __html:
              "window.__bootErrors=[];window.addEventListener('error',function(e){window.__bootErrors.push(String(e.message||e.type)+' @ '+(e.filename||'')+':'+(e.lineno||0))});window.addEventListener('unhandledrejection',function(e){window.__bootErrors.push('PROMISE: '+String(e.reason))})",
          }}
        />
        {children}
      </body>
    </html>
  );
}
