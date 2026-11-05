import type { ReactElement } from "react";
import ReactMarkdown from "react-markdown";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";

export default function GoalMarkdown({ content }: { content: string }): ReactElement {
  return <div className="goal-markdown"><ReactMarkdown remarkPlugins={[remarkGfm, remarkBreaks]}>{content}</ReactMarkdown></div>;
}
