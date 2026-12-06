import type { TopicSummary } from "./api/client.ts";

export interface LearningPathContext {
  index: number;
  total: number;
  previous: TopicSummary | null;
  next: TopicSummary | null;
}

export function getLearningPathContext(topics: TopicSummary[], currentSlug: string): LearningPathContext | null {
  const index = topics.findIndex((t) => t.slug === currentSlug);
  if (index === -1) return null;
  return {
    index,
    total: topics.length,
    previous: index > 0 ? topics[index - 1] : null,
    next: index < topics.length - 1 ? topics[index + 1] : null,
  };
}
