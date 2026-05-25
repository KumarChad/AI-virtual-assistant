import React, { useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";

import { API_BASE_URL } from "../config";
import {
  buildDueNotifications,
  readNotificationLog,
  saveNotificationLog,
} from "../utils/notificationUtils";

const POLL_INTERVAL_MS = 30 * 1000;
const POLL_REQUEST_TIMEOUT_MS = 10000;
const HIDDEN_PATHS = new Set(["/login", "/signup"]);
let reminderAudioContext = null;

const getPermissionState = () => {
  if (typeof window === "undefined" || typeof Notification === "undefined") {
    return "unsupported";
  }
  return Notification.permission;
};

const getAudioContext = () => {
  if (typeof window === "undefined") {
    return null;
  }

  const BrowserAudioContext = window.AudioContext || window.webkitAudioContext;
  if (!BrowserAudioContext) {
    return null;
  }

  if (!reminderAudioContext) {
    reminderAudioContext = new BrowserAudioContext();
  }

  return reminderAudioContext;
};

const unlockReminderAudio = async () => {
  const audioContext = getAudioContext();
  if (!audioContext) {
    return false;
  }

  if (audioContext.state === "suspended") {
    await audioContext.resume();
  }

  return audioContext.state === "running";
};

const playReminderTone = async () => {
  const audioContext = getAudioContext();
  if (!audioContext) {
    return false;
  }

  if (audioContext.state === "suspended") {
    await audioContext.resume();
  }

  if (audioContext.state !== "running") {
    return false;
  }

  const now = audioContext.currentTime;
  const frequencies = [880, 1174.66];

  frequencies.forEach((frequency, index) => {
    const oscillator = audioContext.createOscillator();
    const gainNode = audioContext.createGain();
    const startAt = now + index * 0.18;

    oscillator.type = "sine";
    oscillator.frequency.setValueAtTime(frequency, startAt);

    gainNode.gain.setValueAtTime(0.0001, startAt);
    gainNode.gain.exponentialRampToValueAtTime(0.14, startAt + 0.02);
    gainNode.gain.exponentialRampToValueAtTime(0.0001, startAt + 0.18);

    oscillator.connect(gainNode);
    gainNode.connect(audioContext.destination);
    oscillator.start(startAt);
    oscillator.stop(startAt + 0.2);
  });

  return true;
};

const showSystemNotification = async (title, options) => {
  if (typeof window === "undefined" || typeof Notification === "undefined") {
    throw new Error("Notifications are not supported in this browser.");
  }

  if (Notification.permission !== "granted") {
    throw new Error("Notifications are not currently allowed.");
  }

  const registration = await navigator.serviceWorker?.getRegistration?.();
  if (registration?.showNotification) {
    await registration.showNotification(title, options);
    return null;
  }

  return new Notification(title, options);
};

const fetchWithTimeout = async (url, options = {}, timeoutMs = POLL_REQUEST_TIMEOUT_MS) => {
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timeoutId = controller ? window.setTimeout(() => controller.abort(), timeoutMs) : null;

  try {
    return await fetch(url, {
      ...options,
      signal: controller?.signal,
    });
  } finally {
    if (timeoutId) {
      window.clearTimeout(timeoutId);
    }
  }
};

const NotificationManager = () => {
  const location = useLocation();
  const [permissionState, setPermissionState] = useState(getPermissionState);
  const [statusMessage, setStatusMessage] = useState("");
  const [toastMessage, setToastMessage] = useState("");

  const shouldRender = useMemo(() => !HIDDEN_PATHS.has(location.pathname), [location.pathname]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return undefined;
    }

    const updatePermission = () => {
      setPermissionState(getPermissionState());
    };

    window.addEventListener("focus", updatePermission);
    return () => {
      window.removeEventListener("focus", updatePermission);
    };
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") {
      return undefined;
    }

    const prepareAudio = () => {
      unlockReminderAudio().catch(() => {
        // Ignore audio unlock failures; reminder tone will try again later.
      });
    };

    window.addEventListener("pointerdown", prepareAudio);
    window.addEventListener("keydown", prepareAudio);

    return () => {
      window.removeEventListener("pointerdown", prepareAudio);
      window.removeEventListener("keydown", prepareAudio);
    };
  }, []);

  useEffect(() => {
    if (!toastMessage) {
      return undefined;
    }

    const timeoutId = window.setTimeout(() => {
      setToastMessage("");
    }, 6000);

    return () => {
      window.clearTimeout(timeoutId);
    };
  }, [toastMessage]);

  useEffect(() => {
    if (!shouldRender || permissionState !== "granted" || typeof fetch !== "function") {
      return undefined;
    }

    let isCancelled = false;
    let isPolling = false;

    const runNotificationCheck = async () => {
      if (isPolling) {
        return;
      }

      isPolling = true;

      try {
        const [alarmsResponse, eventsResponse] = await Promise.all([
          fetchWithTimeout(`${API_BASE_URL}/alarms/`, { credentials: "include" }),
          fetchWithTimeout(`${API_BASE_URL}/calendar/events/`, { credentials: "include" }),
        ]);

        if (alarmsResponse.status === 401 || eventsResponse.status === 401) {
          return;
        }

        const alarmsData = await alarmsResponse.json();
        const eventsData = await eventsResponse.json();

        if (!alarmsResponse.ok || !eventsResponse.ok) {
          return;
        }

        const currentLog = readNotificationLog();
        const { notifications, deliveredLog } = buildDueNotifications({
          alarms: alarmsData.alarms || [],
          events: eventsData.events || [],
          now: new Date(),
          deliveredLog: currentLog,
        });

        saveNotificationLog(deliveredLog);

        if (isCancelled) {
          return;
        }

        notifications.forEach((notificationPayload) => {
          showSystemNotification(notificationPayload.title, {
            body: notificationPayload.body,
            tag: notificationPayload.id,
          })
            .then((instance) => {
              playReminderTone().catch(() => {
                // Ignore sound playback failures and still show the reminder.
              });
              setToastMessage(`${notificationPayload.title}: ${notificationPayload.body}`);

              if (instance) {
                instance.onclick = () => {
                  instance.close();
                  if (typeof window !== "undefined") {
                    window.focus();
                    window.location.assign(notificationPayload.route);
                  }
                };
              }
            })
            .catch(() => {
              setToastMessage(`${notificationPayload.title}: ${notificationPayload.body}`);
            });
        });
      } catch (error) {
        // Ignore polling failures and try again on the next interval.
      } finally {
        isPolling = false;
      }
    };

    runNotificationCheck();
    const intervalId = window.setInterval(runNotificationCheck, POLL_INTERVAL_MS);

    return () => {
      isCancelled = true;
      window.clearInterval(intervalId);
    };
  }, [permissionState, shouldRender]);

  const requestPermission = async () => {
    if (typeof Notification === "undefined") {
      setPermissionState("unsupported");
      return;
    }

    const result = await Notification.requestPermission();
    setPermissionState(result);

    if (result === "granted") {
      setStatusMessage("System notifications enabled.");
    } else if (result === "denied") {
      setStatusMessage("Notifications were blocked. You can re-enable them in browser settings.");
    }
  };

  const sendTestNotification = () => {
    if (typeof Notification === "undefined" || permissionState !== "granted") {
      return;
    }

    showSystemNotification("Assistant notifications are active", {
      body: "You will receive alarm and calendar reminders here.",
      tag: "assistant-test-notification",
    })
      .then((instance) => {
        playReminderTone().catch(() => {
          // Ignore sound playback failures and keep the test reminder feedback visible.
        });
        setStatusMessage(
          "Test notification sent. If you do not hear a chime or see an OS popup, check browser and system notification settings."
        );
        setToastMessage("Test notification sent: you should also receive alarm and calendar reminders here.");

        if (instance) {
          instance.onclick = () => {
            instance.close();
            if (typeof window !== "undefined") {
              window.focus();
            }
          };
        }
      })
      .catch((error) => {
        setStatusMessage(error.message || "Unable to show a test notification.");
        setToastMessage("Test notification could not be shown by the browser, so this in-app reminder is your fallback.");
      });
  };

  if (!shouldRender) {
    return null;
  }

  const containerStyle = {
    position: "fixed",
    top: "1rem",
    right: "1rem",
    maxWidth: "320px",
    zIndex: 1000,
    padding: "1rem",
    borderRadius: "1rem",
    background: "rgba(19, 50, 77, 0.94)",
    color: "#fff",
    boxShadow: "0 1rem 2rem rgba(0, 0, 0, 0.18)",
  };

  const buttonStyle = {
    marginTop: "0.75rem",
    marginRight: "0.5rem",
    border: "none",
    borderRadius: "999px",
    padding: "0.55rem 0.9rem",
    cursor: "pointer",
    background: "#14b8a6",
    color: "#042f2e",
    fontWeight: 700,
  };

  return (
    <div style={containerStyle}>
      <strong>Notifications</strong>
      {permissionState === "unsupported" && (
        <p style={{ margin: "0.5rem 0 0" }}>This browser does not support notifications.</p>
      )}
      {permissionState === "default" && (
        <>
          <p style={{ margin: "0.5rem 0 0" }}>
            Enable browser notifications to get system popups for alarms and calendar reminders.
          </p>
          <button type="button" style={buttonStyle} onClick={requestPermission}>
            Enable notifications
          </button>
        </>
      )}
      {permissionState === "granted" && (
        <>
          <p style={{ margin: "0.5rem 0 0" }}>
            Notifications are active. Alarm reminders fire at the due time, and calendar reminders fire about 1 hour
            and 30 minutes before events. The app also plays a browser chime when a reminder fires.
          </p>
          <button type="button" style={buttonStyle} onClick={sendTestNotification}>
            Send test notification
          </button>
        </>
      )}
      {permissionState === "denied" && (
        <p style={{ margin: "0.5rem 0 0" }}>
          Notifications are blocked. Re-enable them from your browser site settings if you want reminders.
        </p>
      )}
      {statusMessage && <p style={{ margin: "0.5rem 0 0" }}>{statusMessage}</p>}
      {toastMessage && (
        <div
          style={{
            marginTop: "0.75rem",
            padding: "0.75rem",
            borderRadius: "0.75rem",
            background: "rgba(255,255,255,0.12)",
            color: "#e6fffb",
          }}
        >
          {toastMessage}
        </div>
      )}
    </div>
  );
};

export default NotificationManager;
