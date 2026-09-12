"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

/**
 * Client-side providers wrapper.
 *
 * Isolates all client-boundary providers so that app/layout.tsx remains a
 * Server Component and can export the `metadata` object required by Next.js.
 *
 * The `useState` pattern creates one QueryClient per session, which is the
 * recommended approach from the TanStack Query + Next.js App Router docs.
 *
 * Additional providers (e.g. Auth.js SessionProvider in T-009) are added
 * here, not in layout.tsx.
 */
export default function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(() => new QueryClient());

  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}
