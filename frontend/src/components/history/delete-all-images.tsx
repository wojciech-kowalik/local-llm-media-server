import { useState } from "react"
import { toast } from "sonner"
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/context/auth-context"

export function DeleteAllImages({ onDeleted }: { onDeleted: () => void }) {
  const { client } = useAuth()
  const [pending, setPending] = useState(false)
  const run = async () => {
    setPending(true)
    try {
      const { deleted } = await client.purgeImages("all")
      toast.success(`Deleted ${deleted} image${deleted === 1 ? "" : "s"}`)
      onDeleted()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    } finally {
      setPending(false)
    }
  }
  return (
    <AlertDialog>
      <AlertDialogTrigger render={<Button size="sm" variant="destructive" disabled={pending}>Delete all images</Button>} />
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete all images?</AlertDialogTitle>
          <AlertDialogDescription>
            Every generated image and uploaded reference photo is deleted from the server. This cannot be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={run}>Delete all</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
