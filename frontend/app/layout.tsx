import type { Metadata } from "next";
import { Inter } from "next/font/google";

import { Providers } from "@/_app/providers";
import "@/_app/styles/globals.css";

const inter = Inter({
  subsets: ["latin", "cyrillic"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "Кафедра · SkillProof", template: "%s · Кафедра" },
  description: "Практические работы: задания, сдача, проверка и защита",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ru" className={`${inter.variable} antialiased`}>
      <body className="min-h-dvh">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
