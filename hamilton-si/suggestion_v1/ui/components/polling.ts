"use client";

import { DependencyList, startTransition, useCallback, useEffect, useRef, useState } from "react";

interface PollingOptions<T> {
  enabled?: boolean;
  intervalMs?: number;
  dependencies?: DependencyList;
  initialData?: T | null;
}

export function usePollingResource<T>(
  loader: () => Promise<T>,
  options: PollingOptions<T> = {},
) {
  const {
    enabled = true,
    intervalMs,
    dependencies = [],
    initialData = null,
  } = options;
  const [data, setData] = useState<T | null>(initialData);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(enabled && initialData === null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const inFlightRef = useRef(false);
  const loaderRef = useRef(loader);
  const enabledRef = useRef(enabled);

  useEffect(() => {
    loaderRef.current = loader;
  }, [loader]);

  useEffect(() => {
    enabledRef.current = enabled;
  }, [enabled]);

  const load = useCallback(async (mode: "initial" | "refresh") => {
    if (!enabledRef.current || inFlightRef.current) {
      return;
    }
    inFlightRef.current = true;
    if (mode === "initial") {
      setIsLoading(true);
    } else {
      setIsRefreshing(true);
    }

    try {
      const result = await loaderRef.current();
      startTransition(() => {
        setData(result);
        setError(null);
      });
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Request failed";
      setError(message);
    } finally {
      inFlightRef.current = false;
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    if (!enabled) {
      setIsLoading(false);
      setIsRefreshing(false);
      return;
    }
    void load("initial");
  }, [enabled, load, ...dependencies]);

  useEffect(() => {
    if (!enabled || !intervalMs) {
      return;
    }
    const id = window.setInterval(() => {
      if (document.visibilityState === "hidden") {
        return;
      }
      void load("refresh");
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [enabled, intervalMs, load, ...dependencies]);

  return {
    data,
    error,
    isLoading,
    isRefreshing,
    reload: () => load("refresh"),
  };
}
