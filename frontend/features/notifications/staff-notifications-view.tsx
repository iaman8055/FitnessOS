"use client";

import { PageHeader } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

import { useMyNotifications, useReadAll } from "./api";
import { NotificationList } from "./inbox";
import { NotificationPreferencesCard } from "./preferences";

export function StaffNotificationsView() {
  const { data, error, isPending, refetch } = useMyNotifications(30_000);
  const readAll = useReadAll();
  return (
    <div className="space-y-5">
      <PageHeader title="Notifications" description="Your recent notifications and how you’d like to receive them." />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-3">
            <CardTitle>Recent</CardTitle>
            {data && data.unread > 0 && (
              <Button size="sm" variant="ghost" disabled={readAll.isPending} onClick={() => readAll.mutate()}>
                Mark all read
              </Button>
            )}
          </CardHeader>
          <CardContent>
            {isPending ? (
              <Skeleton className="h-48" />
            ) : error ? (
              <ErrorState error={error} title="Couldn't load notifications" onRetry={() => void refetch()} />
            ) : (
              <NotificationList items={data.items} />
            )}
          </CardContent>
        </Card>
        <NotificationPreferencesCard />
      </div>
    </div>
  );
}
