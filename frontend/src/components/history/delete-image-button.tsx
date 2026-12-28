import { useState } from "react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/context/auth-context"

export function DeleteImageButton({ name, onDeleted }: { name: string; onDeleted: () => void }) {
  const { client } = useAuth()
  const [pending, setPending] = useState(false)
  const run = async () => {
    setPending(true)
    try {
      await client.deleteImage(name)
      onDeleted()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    } finally {
      setPending(false)
    }
  }
  return <Button size="xs" variant="outline" disabled={pending} onClick={run} aria-label={`Delete ${name}`}>Delete</Button>
}
