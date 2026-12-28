import type { ReactNode } from "react";
import "../stitch.css";

const fonts = [
  "https://fonts.googleapis.com/css2?family=Afacad+Flux:wght@600;700&display=swap",
  "https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap",
  "https://fonts.googleapis.com/css2?family=Source+Code+Pro:wght@500&display=swap",
  "https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=block",
];

export default function DashboardLayout({
  children,
}: Readonly<{
  children: ReactNode;
}>) {
  return (
    <>
      {fonts.map((href) => (
        <link key={href} rel="stylesheet" href={href} precedence="default" />
      ))}
      {children}
    </>
  );
}
