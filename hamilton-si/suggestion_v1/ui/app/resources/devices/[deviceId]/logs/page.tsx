import { DeviceLogsPage } from "@/components/resources/device-logs-page";

export default async function DeviceLogsRoute({
  params,
}: {
  params: Promise<{ deviceId: string }>;
}) {
  const { deviceId } = await params;
  return <DeviceLogsPage deviceId={deviceId} />;
}
