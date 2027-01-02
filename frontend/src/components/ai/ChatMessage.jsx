import React, { memo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

const plugins = [remarkGfm];
const NewTab = ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
// A picture in a reply would be fetched from wherever the model says, so only its address is shown.
const components = { a: NewTab, img: ({ src, alt }) => <NewTab href={src}>{alt || src}</NewTab> };

const isHidden = ({ role, content }) => role === 'tool' || typeof content !== 'string' || !content
  || (role === 'user' && content.startsWith('[SYSTEM'));

const ChatMessage = memo(({ message }) => {
  if (isHidden(message)) return null;
  const isUser = message.role === 'user';
  return (
    <div className={`ai-chat-message flex flex-col ${isUser ? 'items-end' : 'items-start'} my-2`}>
      <div className={`p-3 rounded-lg max-w-[90%] text-sm shadow-xs ${isUser ? 'bg-blue-600 text-white' : 'bg-neutral-100 dark:bg-neutral-900 text-neutral-900 dark:text-neutral-100'}`}>
        {isUser ? <div className="whitespace-pre-wrap">{message.content}</div> : (
          <div className="markdown-body"><ReactMarkdown remarkPlugins={plugins} components={components}>{message.content}</ReactMarkdown></div>
        )}
      </div>
    </div>
  );
});
ChatMessage.displayName = 'ChatMessage';
export default ChatMessage;
