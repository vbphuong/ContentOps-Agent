import './globals.css';

export const metadata = {
  title: 'ContentOps-Agent — Keep Your Voice, Scale Your Shorts',
  description:
    'Hệ thống sản xuất video ngắn đa kênh giữ nguyên giọng thật của bạn và chặn lặp khuôn AI.',
};

export default function RootLayout({ children }) {
  return (
    <html lang="vi">
      <body>{children}</body>
    </html>
  );
}
