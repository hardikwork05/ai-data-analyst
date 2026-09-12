import type { Metadata } from "next";
import { Archivo, Inter } from "next/font/google";
import Providers from "./providers";
import "./globals.css";

const archivo = Archivo({ subsets: ["latin"], variable: "--font-archivo", axes: ["wdth"], display: "swap" });
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });

export const metadata: Metadata = {
  title: "Data Analyst",
  description:
    "Ask a question in English. The operation is chosen for you, pandas computes the number, and you are shown exactly what was run.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${archivo.variable} ${inter.variable} h-full antialiased`}>
      <body className="body-font min-h-full">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
