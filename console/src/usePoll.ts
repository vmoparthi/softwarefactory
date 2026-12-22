import { useCallback, useEffect, useRef, useState } from "react";
import { Problem } from "./api";

/** Loads again every two seconds while the tab is open, and after `reload`. */
export function usePoll<T>(load: () => Promise<T>): {
  data: T | null;
  problem: Problem | null;
  reload: () => Promise<void>;
} {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const newest = useRef(0);

  const reload = useCallback(async () => {
    const turn = ++newest.current;
    try {
      const found = await load();
      if (turn !== newest.current) return; // a newer answer is on its way
      setData(found);
      setProblem(null);
    } catch (error) {
      if (turn !== newest.current) return;
      setProblem(error instanceof Problem ? error : new Problem(String(error), 0));
    }
  }, [load]);

  useEffect(() => {
    void reload();
    const timer = setInterval(() => {
      if (!document.hidden) void reload();
    }, 2000);
    return () => {
      clearInterval(timer);
      newest.current++;
    };
  }, [reload]);

  return { data, problem, reload };
}
