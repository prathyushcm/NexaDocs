import type { Metadata } from "next";
import Script from "next/script";
import "./globals.css";

export const metadata: Metadata = {
  title: "NexaDocs — Intelligent Document Workspace",
  description:
    "Your documents. Your knowledge. Intelligently connected. Multi-user document Q&A powered by Retrieval-Augmented Generation.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      data-theme="dark"
      data-scroll-behavior="smooth"
      suppressHydrationWarning
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col bg-background text-foreground font-sans">
        <Script id="nexadocs-theme-init" strategy="beforeInteractive">
          {"try{var t=localStorage.getItem('nexadocs-theme');if(t==='light'||t==='dark'){document.documentElement.setAttribute('data-theme',t);}}catch(e){}"}
        </Script>
        {children}
      </body>
    </html>
  );
}
