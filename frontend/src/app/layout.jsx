import "./globals.css";

export const metadata = {
  title: "Agentic AI Hiring Automation",
  description: "Stateful Human-in-the-Loop Multi-Agent Recruitment Console",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
