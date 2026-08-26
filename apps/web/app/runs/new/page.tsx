"use client";

// Form tạo run đã nằm ngay dashboard (PLAN.md §17.2 gộp vào §17.1) — giữ route
// cũ để link/bookmark không gãy, chuyển thẳng về trang đầu.

import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function NewRunRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/");
  }, [router]);
  return <p className="muted">Đang chuyển về trang chạy run…</p>;
}
