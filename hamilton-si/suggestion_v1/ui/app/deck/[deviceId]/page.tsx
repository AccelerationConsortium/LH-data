import { DeckDevicePage } from "@/components/deck/deck-device-page";

export default async function DeckDeviceRoute({
  params,
}: {
  params: Promise<{ deviceId: string }>;
}) {
  const { deviceId } = await params;
  return <DeckDevicePage deviceId={deviceId} />;
}
