/** Version cell of the booking tables: the version, with the requester's comment under it in small gray text. */
export default function VersionCell({ version, comment }: { version: string; comment?: string | null }) {
  const text = comment?.trim()
  return (
    <td className="td">
      <span className="whitespace-nowrap">{version}</span>
      {text && <div className="mt-0.5 line-clamp-2 max-w-48 text-xs leading-snug text-slate-400 whitespace-pre-line break-words" title={text} data-testid="booking-comment">{text}</div>}
    </td>
  )
}
