const NOTIFICATION_STORAGE_KEY = "assistant-notification-log-v1";
const DEFAULT_LOOKBACK_MS = 90 * 1000;
const PRUNE_AFTER_MS = 7 * 24 * 60 * 60 * 1000;

const formatDateKey = (value) => {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
};

const combineDateAndTime = (dateValue, timeValue) => {
  const [hours, minutes] = String(timeValue || "00:00")
    .split(":")
    .map((part) => Number(part));

  return new Date(
    dateValue.getFullYear(),
    dateValue.getMonth(),
    dateValue.getDate(),
    Number.isFinite(hours) ? hours : 0,
    Number.isFinite(minutes) ? minutes : 0,
    0,
    0
  );
};

const eventStartDate = (event) => {
  const [year, month, day] = event.event_date.split("-").map(Number);
  const [hours, minutes] = event.event_time.split(":").map(Number);
  return new Date(year, month - 1, day, hours, minutes, 0, 0);
};

export const readNotificationLog = () => {
  if (typeof window === "undefined" || !window.localStorage) {
    return {};
  }

  try {
    const rawValue = window.localStorage.getItem(NOTIFICATION_STORAGE_KEY);
    return rawValue ? JSON.parse(rawValue) : {};
  } catch (error) {
    return {};
  }
};

export const saveNotificationLog = (value) => {
  if (typeof window === "undefined" || !window.localStorage) {
    return;
  }

  try {
    window.localStorage.setItem(NOTIFICATION_STORAGE_KEY, JSON.stringify(value));
  } catch (error) {
    // Ignore storage failures and continue with in-memory behavior.
  }
};

export const pruneNotificationLog = (value, now = new Date()) => {
  const threshold = now.getTime() - PRUNE_AFTER_MS;
  return Object.fromEntries(
    Object.entries(value || {}).filter(([, timestamp]) => {
      const parsed = Date.parse(timestamp);
      return Number.isFinite(parsed) && parsed >= threshold;
    })
  );
};

export const buildDueNotifications = ({
  alarms = [],
  events = [],
  now = new Date(),
  deliveredLog = {},
  lookbackMs = DEFAULT_LOOKBACK_MS,
}) => {
  const notifications = [];
  const updatedLog = { ...pruneNotificationLog(deliveredLog, now) };

  alarms.forEach((alarm) => {
    const dueAt = combineDateAndTime(now, alarm.time);
    const timeSinceDue = now.getTime() - dueAt.getTime();
    const alarmKey = `alarm:${alarm.id}:${formatDateKey(now)}`;

    if (timeSinceDue >= 0 && timeSinceDue <= lookbackMs && !updatedLog[alarmKey]) {
      notifications.push({
        id: alarmKey,
        title: `Alarm: ${alarm.label || "Alarm"}`,
        body: `It is ${alarm.time}. Your alarm is due now.`,
        route: "/alarms",
      });
      updatedLog[alarmKey] = now.toISOString();
    }
  });

  events.forEach((event) => {
    const eventStart = eventStartDate(event);
    const diffMs = eventStart.getTime() - now.getTime();
    const withinHourKey = `event:${event.id}:${event.event_date}:${event.event_time}:60`;
    const withinThirtyKey = `event:${event.id}:${event.event_date}:${event.event_time}:30`;
    const startKey = `event:${event.id}:${event.event_date}:${event.event_time}:start`;

    if (diffMs <= lookbackMs && diffMs >= -lookbackMs && !updatedLog[startKey]) {
      notifications.push({
        id: startKey,
        title: `Calendar: ${event.title}`,
        body: `This event is starting now at ${event.event_time}.`,
        route: "/calendar",
      });
      updatedLog[startKey] = now.toISOString();
      return;
    }

    if (diffMs > 0 && diffMs <= 30 * 60 * 1000 && !updatedLog[withinThirtyKey]) {
      notifications.push({
        id: withinThirtyKey,
        title: `Upcoming event: ${event.title}`,
        body: `Starts in 30 minutes or less on ${event.event_date} at ${event.event_time}.`,
        route: "/calendar",
      });
      updatedLog[withinThirtyKey] = now.toISOString();
      return;
    }

    if (diffMs > 30 * 60 * 1000 && diffMs <= 60 * 60 * 1000 && !updatedLog[withinHourKey]) {
      notifications.push({
        id: withinHourKey,
        title: `Upcoming event: ${event.title}`,
        body: `Starts within 1 hour on ${event.event_date} at ${event.event_time}.`,
        route: "/calendar",
      });
      updatedLog[withinHourKey] = now.toISOString();
    }
  });

  return { notifications, deliveredLog: updatedLog };
};
