import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SCG Procurement AI - Dashboard",
  description: "Human-in-the-loop dashboard for reviewing OCR results and approving SKU matches",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="th">
      <body className="antialiased" suppressHydrationWarning>
        {children}
      </body>
    </html>
  );
}