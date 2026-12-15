import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  type ReactNode,
} from "react";
import { streamContinueTutorMessage, streamTutorMessage } from "../api/client.ts";
import { classifyTutorError } from "../tutorState.ts";
import {
  createInitialTutorStreamMap,
  getActiveStreamConversationId,
  getStreamForConversation,
  tutorStreamReducer,
  type TutorStreamEntry,
  type TutorStreamMap,
} from "../tutorStreamState.ts";

export interface StartTutorStreamParams {
  conversationId: string;
  content: string;
  prerequisiteInstruction?: string | null;
  apiBase?: string;
}

export interface ContinueTutorStreamParams {
  conversationId: string;
  messageId: string;
  existingContent: string;
  apiBase?: string;
}

export interface TutorStreamContextValue {
  streamsByConversation: TutorStreamMap;
  activeStreamConversationId: string | null;
  streamingContent: string;
  isStreaming: boolean;
  streamError: string | null;
  getConversationStream: (conversationId: string | null | undefined) => TutorStreamEntry | null;
  startTutorStream: (params: StartTutorStreamParams) => Promise<void>;
  continueTutorStream: (params: ContinueTutorStreamParams) => Promise<void>;
  stopTutorStream: (conversationId?: string | null) => void;
  clearConversationStream: (conversationId: string) => void;
  clearConversationStreamError: (conversationId: string) => void;
}

const TutorStreamContext = createContext<TutorStreamContextValue | null>(null);

interface TutorStreamProviderProps {
  apiBase: string;
  onStreamComplete?: (conversationId: string) => void;
  children: ReactNode;
}

export function TutorStreamProvider({
  apiBase,
  onStreamComplete,
  children,
}: TutorStreamProviderProps) {
  const [streamsByConversation, dispatch] = useReducer(
    tutorStreamReducer,
    undefined,
    createInitialTutorStreamMap,
  );
  const abortControllersRef = useRef<Map<string, AbortController>>(new Map());
  const onStreamCompleteRef = useRef(onStreamComplete);
  onStreamCompleteRef.current = onStreamComplete;

  useEffect(() => {
    const handleBeforeUnload = () => {
      for (const controller of abortControllersRef.current.values()) {
        controller.abort();
      }
      abortControllersRef.current.clear();
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, []);

  const activeStreamConversationId = useMemo(
    () => getActiveStreamConversationId(streamsByConversation),
    [streamsByConversation],
  );

  const activeEntry = activeStreamConversationId
    ? streamsByConversation[activeStreamConversationId] ?? null
    : null;

  const getConversationStream = useCallback(
    (conversationId: string | null | undefined) =>
      getStreamForConversation(streamsByConversation, conversationId),
    [streamsByConversation],
  );

  const startTutorStream = useCallback(
    async ({
      conversationId,
      content,
      prerequisiteInstruction = null,
      apiBase: overrideApiBase,
    }: StartTutorStreamParams) => {
      const existingController = abortControllersRef.current.get(conversationId);
      if (existingController) {
        existingController.abort();
      }

      const controller = new AbortController();
      abortControllersRef.current.set(conversationId, controller);

      const now = Date.now();
      const userTempId = `u-${now}`;
      const asstTempId = `a-${now}`;

      dispatch({
        type: "STREAM_START",
        conversationId,
        mode: "send",
        pendingUserMessage: { id: userTempId, content },
        assistantMessageId: asstTempId,
        initialContent: "",
      });

      let terminated = false;
      try {
        await streamTutorMessage(
          overrideApiBase ?? apiBase,
          conversationId,
          content,
          {
            onToken: (chunk) => {
              dispatch({
                type: "STREAM_TOKEN",
                conversationId,
                chunk,
                isContinuation: false,
              });
            },
            onDone: (meta) => {
              terminated = true;
              const finalId = meta.assistant_message_id ?? meta.message_id ?? asstTempId;
              dispatch({
                type: "STREAM_DONE",
                conversationId,
                finalMessageId: finalId,
                truncated: Boolean(meta.truncated),
                completedAt: Date.now(),
              });
              onStreamCompleteRef.current?.(conversationId);
            },
            onError: (err) => {
              terminated = true;
              dispatch({
                type: "STREAM_ERROR",
                conversationId,
                message: err.message,
              });
            },
          },
          controller.signal,
          fetch,
          prerequisiteInstruction,
        );
      } catch (err) {
        if ((err as { name?: string })?.name !== "AbortError") {
          terminated = true;
          dispatch({
            type: "STREAM_ERROR",
            conversationId,
            message: classifyTutorError(err).message,
          });
        } else {
          terminated = true;
        }
      } finally {
        if (abortControllersRef.current.get(conversationId) === controller) {
          abortControllersRef.current.delete(conversationId);
        }
        if (!terminated) {
          dispatch({ type: "STREAM_STOP", conversationId });
        }
      }
    },
    [apiBase],
  );

  const continueTutorStream = useCallback(
    async ({
      conversationId,
      messageId,
      existingContent,
      apiBase: overrideApiBase,
    }: ContinueTutorStreamParams) => {
      const existingController = abortControllersRef.current.get(conversationId);
      if (existingController) {
        existingController.abort();
      }

      const controller = new AbortController();
      abortControllersRef.current.set(conversationId, controller);

      dispatch({
        type: "STREAM_START",
        conversationId,
        mode: "continue",
        pendingUserMessage: null,
        assistantMessageId: messageId,
        initialContent: existingContent,
      });

      let terminated = false;
      try {
        await streamContinueTutorMessage(
          overrideApiBase ?? apiBase,
          conversationId,
          messageId,
          {
            onToken: (chunk) => {
              dispatch({
                type: "STREAM_TOKEN",
                conversationId,
                chunk,
                isContinuation: true,
              });
            },
            onDone: (meta) => {
              terminated = true;
              const finalId = meta.assistant_message_id ?? meta.message_id ?? messageId;
              dispatch({
                type: "STREAM_DONE",
                conversationId,
                finalMessageId: finalId,
                truncated: Boolean(meta.truncated),
                completedAt: Date.now(),
              });
              onStreamCompleteRef.current?.(conversationId);
            },
            onError: (err) => {
              terminated = true;
              dispatch({
                type: "STREAM_ERROR",
                conversationId,
                message: err.message,
              });
            },
          },
          controller.signal,
        );
      } catch (err) {
        if ((err as { name?: string })?.name !== "AbortError") {
          terminated = true;
          dispatch({
            type: "STREAM_ERROR",
            conversationId,
            message: classifyTutorError(err).message,
          });
        } else {
          terminated = true;
        }
      } finally {
        if (abortControllersRef.current.get(conversationId) === controller) {
          abortControllersRef.current.delete(conversationId);
        }
        if (!terminated) {
          dispatch({ type: "STREAM_STOP", conversationId });
        }
      }
    },
    [apiBase],
  );

  const stopTutorStream = useCallback(
    (conversationId?: string | null) => {
      const targetId = conversationId ?? activeStreamConversationId;
      if (!targetId) return;
      const controller = abortControllersRef.current.get(targetId);
      if (controller) {
        controller.abort();
        abortControllersRef.current.delete(targetId);
      }
      dispatch({ type: "STREAM_STOP", conversationId: targetId });
    },
    [activeStreamConversationId],
  );

  const clearConversationStream = useCallback((conversationId: string) => {
    dispatch({ type: "CLEAR_STREAM", conversationId });
  }, []);

  const clearConversationStreamError = useCallback((conversationId: string) => {
    dispatch({ type: "CLEAR_STREAM_ERROR", conversationId });
  }, []);

  const value = useMemo<TutorStreamContextValue>(
    () => ({
      streamsByConversation,
      activeStreamConversationId,
      streamingContent: activeEntry?.streamingContent ?? "",
      isStreaming: activeStreamConversationId !== null,
      streamError: activeEntry?.streamError ?? null,
      getConversationStream,
      startTutorStream,
      continueTutorStream,
      stopTutorStream,
      clearConversationStream,
      clearConversationStreamError,
    }),
    [
      streamsByConversation,
      activeStreamConversationId,
      activeEntry,
      getConversationStream,
      startTutorStream,
      continueTutorStream,
      stopTutorStream,
      clearConversationStream,
      clearConversationStreamError,
    ],
  );

  return (
    <TutorStreamContext.Provider value={value}>{children}</TutorStreamContext.Provider>
  );
}

export function useTutorStream(): TutorStreamContextValue {
  const ctx = useContext(TutorStreamContext);
  if (!ctx) {
    throw new Error("useTutorStream must be used within a TutorStreamProvider.");
  }
  return ctx;
}
