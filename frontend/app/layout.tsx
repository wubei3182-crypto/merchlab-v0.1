import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "商策AI MerchLab",
  description: "中小电商商家的经营利润诊断、策略推荐与增长实验平台"
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
