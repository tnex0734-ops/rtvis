import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { wsUrl } from "../lib/api";
import type { BusMessage, CameraRuntime, DetectionEvent } from "../lib/types";
import { useAuth } from "../auth/AuthProvider";

type Listener = (message: BusMessage) => void;

interface StreamValue {
  connected: boolean;
  recent: DetectionEvent[];
  runtimes: Record<string, CameraRuntime>;
  subscribe: (listener: Listener) => () => void;
}

const StreamContext = createContext<StreamValue | null>(null);
const MAX_RECENT = 60;

/** Single authenticated `/ws/events` connection shared by every page, with backoff reconnect. */
export function EventStreamProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [connected, setConnected] = useState(false);
  const [recent, setRecent] = useState<DetectionEvent[]>([]);
  const [runtimes, setRuntimes] = useState<Record<string, CameraRuntime>>({});
  const listeners = useRef(new Set<Listener>());

  useEffect(() => {
    if (!user) return;
    let socket: WebSocket | null = null;
    let cancelled = false;
    let attempt = 0;
    let timer: number | undefined;

    const connect = async () => {
      try {
        const url = await wsUrl("/ws/events");
        if (cancelled) return;
        socket = new WebSocket(url);
      } catch {
        schedule();
        return;
      }
      socket.onopen = () => {
        attempt = 0;
        setConnected(true);
      };
      socket.onmessage = (event) => {
        let message: BusMessage;
        try {
          message = JSON.parse(event.data as string) as BusMessage;
        } catch {
          return;
        }
        if (message.type === "event") {
          setRecent((prev) => [message.data, ...prev].slice(0, MAX_RECENT));
        } else if (message.type === "camera_status") {
          setRuntimes((prev) => ({ ...prev, [message.camera_id]: message.data }));
        }
        listeners.current.forEach((listener) => listener(message));
      };
      socket.onclose = () => {
        setConnected(false);
        if (!cancelled) schedule();
      };
      socket.onerror = () => socket?.close();
    };

    const schedule = () => {
      attempt += 1;
      const delay = Math.min(15000, 1000 * 2 ** Math.min(attempt, 4));
      timer = window.setTimeout(connect, delay);
    };

    connect();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      socket?.close();
      setConnected(false);
    };
  }, [user]);

  const subscribe = useCallback((listener: Listener) => {
    listeners.current.add(listener);
    return () => {
      listeners.current.delete(listener);
    };
  }, []);

  return <StreamContext.Provider value={{ connected, recent, runtimes, subscribe }}>{children}</StreamContext.Provider>;
}

export function useEventStream(): StreamValue {
  const value = useContext(StreamContext);
  if (!value) throw new Error("useEventStream must be used inside EventStreamProvider");
  return value;
}

/** Calls `handler` for each bus message; handler identity changes are respected. */
export function useBusMessages(handler: Listener) {
  const { subscribe } = useEventStream();
  const ref = useRef(handler);
  ref.current = handler;
  useEffect(() => subscribe((message) => ref.current(message)), [subscribe]);
}
