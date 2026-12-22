"use client";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api";

/** Load a GET endpoint. `reload` refetches; errors are surfaced, never swallowed. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string>("");
  const [notFound, setNotFound] = useState(false);
  const [loading, setLoading] = useState(Boolean(path));
  const load = useCallback(async () => {
    if (!path) return;
    try {
      setData(await api<T>(path));
      setError("");
      setNotFound(false);
    } catch (e) {
      setNotFound(e instanceof ApiError && e.status === 404);
      setError(e instanceof ApiError ? e.message : "Could not reach the server.");
    } finally {
      setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    // Fetch-on-mount: the setState calls happen after the awaited response, not synchronously.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);
  return { data, error, notFound, loading, reload: load, setData };
}
