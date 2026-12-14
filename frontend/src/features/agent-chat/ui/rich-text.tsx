import { Fragment } from "react"

type Block = { kind: "text"; value: string } | { kind: "code"; value: string }

/** Делит ответ модели на абзацы и блоки ```кода```. Markdown целиком не разбираем: без новых зависимостей. */
export function splitBlocks(text: string): Block[] {
  const blocks: Block[] = []
  const parts = text.split(/```[^\n`]*\n?/)
  parts.forEach((part, index) => {
    const inCode = index % 2 === 1
    if (inCode) {
      const value = part.replace(/\n$/, "")
      if (value) blocks.push({ kind: "code", value })
      return
    }
    for (const paragraph of part.split(/\n{2,}/)) {
      const value = paragraph.trim()
      if (value) blocks.push({ kind: "text", value })
    }
  })
  return blocks
}

function InlineCode({ text }: { text: string }) {
  const parts = text.split(/`([^`\n]+)`/)
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <code key={index} className="font-mono text-xs">
            {part}
          </code>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        )
      )}
    </>
  )
}

/**
 * Текст сообщения: абзацы с отступом 8px, код моноширинным 12px (как в макете экрана 7).
 */
export function RichText({ text }: { text: string }) {
  const blocks = splitBlocks(text)
  return (
    <>
      {blocks.map((block, index) =>
        block.kind === "code" ? (
          <pre
            key={index}
            className="m-0 overflow-x-auto font-mono text-xs leading-normal whitespace-pre text-foreground not-first:mt-2"
          >
            {block.value}
          </pre>
        ) : (
          <p key={index} className="m-0 whitespace-pre-line not-first:mt-2">
            <InlineCode text={block.value} />
          </p>
        )
      )}
    </>
  )
}
