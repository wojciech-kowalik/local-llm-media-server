import { FileAudio, Image } from "lucide-react"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useUi, type HistoryTab } from "@/context/ui-context"
import { ImagesTable } from "./images-table"
import { TranscriptionsTable } from "./transcriptions-table"

export function HistoryPanel() {
  const { historyTab, setHistoryTab } = useUi()
  return (
    <Tabs value={historyTab} onValueChange={(v) => setHistoryTab(v as HistoryTab)}>
      <div className="sticky top-[49px] z-20 -mx-3 bg-muted/95 px-3 py-1 backdrop-blur md:top-(--pinned-h)">
        <TabsList>
          <TabsTrigger value="transcriptions"><FileAudio aria-hidden />transcriptions</TabsTrigger>
          <TabsTrigger value="images"><Image aria-hidden />images</TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="transcriptions"><TranscriptionsTable /></TabsContent>
      <TabsContent value="images"><ImagesTable /></TabsContent>
    </Tabs>
  )
}
