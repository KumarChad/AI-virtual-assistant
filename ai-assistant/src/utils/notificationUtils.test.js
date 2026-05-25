import { buildDueNotifications, pruneNotificationLog } from "./notificationUtils";

describe("notification utilities", () => {
  test("creates an alarm notification when an alarm is due", () => {
    const now = new Date(2026, 5, 20, 8, 15, 30);
    const { notifications } = buildDueNotifications({
      alarms: [{ id: 1, time: "08:15", label: "Morning workout" }],
      events: [],
      now,
      deliveredLog: {},
    });

    expect(notifications).toHaveLength(1);
    expect(notifications[0].title).toMatch(/Morning workout/);
  });

  test("creates a one-hour calendar reminder", () => {
    const now = new Date(2026, 5, 20, 9, 15, 0);
    const { notifications } = buildDueNotifications({
      alarms: [],
      events: [
        {
          id: 2,
          event_date: "2026-06-20",
          event_time: "10:00",
          title: "Project sync",
        },
      ],
      now,
      deliveredLog: {},
    });

    expect(notifications).toHaveLength(1);
    expect(notifications[0].body).toMatch(/1 hour/i);
  });

  test("creates a thirty-minute calendar reminder when the event is closer", () => {
    const now = new Date(2026, 5, 20, 9, 40, 0);
    const { notifications } = buildDueNotifications({
      alarms: [],
      events: [
        {
          id: 3,
          event_date: "2026-06-20",
          event_time: "10:00",
          title: "Interview prep",
        },
      ],
      now,
      deliveredLog: {},
    });

    expect(notifications).toHaveLength(1);
    expect(notifications[0].body).toMatch(/30 minutes/i);
  });

  test("does not duplicate a notification that was already delivered", () => {
    const now = new Date(2026, 5, 20, 8, 15, 30);
    const { notifications } = buildDueNotifications({
      alarms: [{ id: 1, time: "08:15", label: "Morning workout" }],
      events: [],
      now,
      deliveredLog: {
        "alarm:1:2026-06-20": now.toISOString(),
      },
    });

    expect(notifications).toHaveLength(0);
  });

  test("prunes old notification history entries", () => {
    const now = new Date(2026, 5, 20, 12, 0, 0);
    const pruned = pruneNotificationLog(
      {
        recent: new Date(2026, 5, 19, 12, 0, 0).toISOString(),
        stale: new Date(2026, 4, 1, 12, 0, 0).toISOString(),
      },
      now
    );

    expect(pruned.recent).toBeDefined();
    expect(pruned.stale).toBeUndefined();
  });
});
