"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, type Me } from "@/lib/api";

interface SessionValue {
  me: Me;
  refresh: () => Promise<void>;
}

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const load = useCallback(
    () =>
      api<Me>("/auth/me").then(setMe, (e) => {
        if (e instanceof ApiError && e.status === 401) {
          router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
        } else {
          setFailed(e instanceof Error ? e.message : "The server could not be reached.");
        }
      }),
    [router],
  );
  const refresh = useCallback(async () => {
    await load();
  }, [load]);

  useEffect(() => {
    load();
  }, [load]);

  if (failed) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <p className="font-semibold">The MedGuardian server could not be reached.</p>
        <p className="mt-1 text-ink-soft">{failed} Check that the backend is running, then reload.</p>
      </div>
    );
  }
  if (!me) return <div className="p-8 text-ink-soft" aria-busy="true">Loading your records…</div>;
  return <SessionContext.Provider value={{ me, refresh }}>{children}</SessionContext.Provider>;
}
