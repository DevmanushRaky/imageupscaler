import "./globals.css";

export const metadata = {
  title: "AI Image Studio",
  description: "Repair, clean and upscale images for HD and large-format print",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
