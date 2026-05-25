import axios from "axios";
import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { API_BASE_URL } from "../config";
import styles from "../styles/calendar.module.css";

const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

const formatDateKey = (value) => {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
};

const parseDateKey = (dateKey) => {
  const [year, month, day] = dateKey.split("-").map(Number);
  return new Date(year, month - 1, day);
};

const CalendarPage = () => {
  const navigate = useNavigate();
  const today = useMemo(() => new Date(), []);
  const [currentMonth, setCurrentMonth] = useState(today.getMonth());
  const [currentYear, setCurrentYear] = useState(today.getFullYear());
  const [selectedDate, setSelectedDate] = useState(formatDateKey(today));
  const [showEventPopup, setShowEventPopup] = useState(false);
  const [events, setEvents] = useState([]);
  const [eventTime, setEventTime] = useState("09:00");
  const [eventTitle, setEventTitle] = useState("");
  const [eventDetails, setEventDetails] = useState("");
  const [editingEvent, setEditingEvent] = useState(null);
  const [statusMessage, setStatusMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");

  const daysInMonth = new Date(currentYear, currentMonth + 1, 0).getDate();
  const firstDayOfMonth = new Date(currentYear, currentMonth, 1).getDay();

  const eventsForVisibleMonth = events.filter((event) => {
    const eventDate = parseDateKey(event.event_date);
    return eventDate.getMonth() === currentMonth && eventDate.getFullYear() === currentYear;
  });

  const eventDates = new Set(eventsForVisibleMonth.map((event) => event.event_date));

  const loadEvents = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/calendar/events/`, {
        credentials: "include",
      });
      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || "Unable to load calendar events.");
      }

      setEvents(data.events || []);
      setErrorMessage("");
    } catch (err) {
      setErrorMessage(err.message || "Unable to load calendar events.");
    }
  };

  useEffect(() => {
    axios
      .get(`${API_BASE_URL}/protected`, { withCredentials: true })
      .then((response) => {
        setStatusMessage(response.data.message);
        loadEvents();
      })
      .catch(() => {
        navigate("/login");
      });
  }, [navigate]);

  const resetForm = () => {
    setEventTime("09:00");
    setEventTitle("");
    setEventDetails("");
    setEditingEvent(null);
  };

  const prevMonth = () => {
    setCurrentMonth((previousMonth) => (previousMonth === 0 ? 11 : previousMonth - 1));
    setCurrentYear((previousYear) => (currentMonth === 0 ? previousYear - 1 : previousYear));
  };

  const nextMonth = () => {
    setCurrentMonth((previousMonth) => (previousMonth === 11 ? 0 : previousMonth + 1));
    setCurrentYear((previousYear) => (currentMonth === 11 ? previousYear + 1 : previousYear));
  };

  const handleDayClick = (day) => {
    const clickedDate = new Date(currentYear, currentMonth, day);
    setSelectedDate(formatDateKey(clickedDate));
    resetForm();
    setShowEventPopup(true);
  };

  const closePopup = () => {
    setShowEventPopup(false);
    resetForm();
  };

  const startEditingEvent = (event) => {
    setSelectedDate(event.event_date);
    setEventTime(event.event_time);
    setEventTitle(event.title);
    setEventDetails(event.details || "");
    setEditingEvent(event);
    setShowEventPopup(true);
  };

  const saveEvent = async () => {
    if (!eventTitle.trim()) {
      setErrorMessage("Please enter an event title.");
      return;
    }

    const payload = {
      event_date: selectedDate,
      event_time: eventTime,
      title: eventTitle.trim(),
      details: eventDetails.trim(),
    };

    const endpoint = editingEvent
      ? `${API_BASE_URL}/calendar/events/${editingEvent.id}`
      : `${API_BASE_URL}/calendar/events/`;
    const method = editingEvent ? "PUT" : "POST";

    try {
      const res = await fetch(endpoint, {
        method,
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || "Unable to save calendar event.");
      }

      setStatusMessage(data.message || "Calendar event saved.");
      setErrorMessage("");
      closePopup();
      await loadEvents();
    } catch (err) {
      setErrorMessage(err.message || "Unable to save calendar event.");
    }
  };

  const deleteEvent = async (eventId) => {
    try {
      const res = await fetch(`${API_BASE_URL}/calendar/events/${eventId}`, {
        method: "DELETE",
        credentials: "include",
      });
      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || "Unable to delete calendar event.");
      }

      setStatusMessage(data.message || "Calendar event deleted.");
      setErrorMessage("");
      await loadEvents();
    } catch (err) {
      setErrorMessage(err.message || "Unable to delete calendar event.");
    }
  };

  const formatEventDate = (dateKey) => {
    const eventDate = parseDateKey(dateKey);
    return `${MONTH_NAMES[eventDate.getMonth()]} ${eventDate.getDate()}, ${eventDate.getFullYear()}`;
  };

  return (
    <div className={styles["calendar-app"]}>
      <div className={styles.toolbar}>
        <button onClick={() => navigate("/")}>back to assistant</button>
      </div>

      <div className={styles.calendar}>
        <h1 className={styles.heading}>Calendar</h1>
        {statusMessage && <p className={styles.message}>{statusMessage}</p>}
        {errorMessage && <p className={styles.error}>{errorMessage}</p>}

        <div className={styles["navigate-date"]}>
          <h2>{MONTH_NAMES[currentMonth]}</h2>
          <h2>{currentYear}</h2>
          <div className={styles.buttons}>
            <button type="button" onClick={prevMonth}>
              Prev
            </button>
            <button type="button" onClick={nextMonth}>
              Next
            </button>
          </div>
        </div>

        <div className={styles.calendardays}>
          <div className={styles.weekdays}>
            {DAY_NAMES.map((day) => (
              <span key={day}>{day}</span>
            ))}
          </div>
          <div className={styles.days}>
            {[...Array(firstDayOfMonth).keys()].map((_, index) => (
              <span key={`empty-${index}`} className={styles.emptyDay} />
            ))}
            {[...Array(daysInMonth).keys()].map((day) => {
              const dayNumber = day + 1;
              const dateKey = formatDateKey(new Date(currentYear, currentMonth, dayNumber));
              const isCurrentDay =
                dayNumber === today.getDate() &&
                currentMonth === today.getMonth() &&
                currentYear === today.getFullYear();
              const hasEvents = eventDates.has(dateKey);

              return (
                <button
                  type="button"
                  key={dayNumber}
                  className={`${styles.dayButton} ${isCurrentDay ? styles.currentDay : ""} ${hasEvents ? styles.hasEvents : ""}`}
                  onClick={() => handleDayClick(dayNumber)}
                >
                  <span>{dayNumber}</span>
                  {hasEvents && <small className={styles.dayDot}>event</small>}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div className={styles.events}>
        <h2 className={styles.sectionTitle}>Saved events</h2>
        {eventsForVisibleMonth.length === 0 ? (
          <p className={styles.emptyState}>No events saved for this month yet.</p>
        ) : (
          eventsForVisibleMonth.map((event) => (
            <div className={styles.event} key={event.id}>
              <div className={styles["event-date-wrapper"]}>
                <div className={styles["event-date"]}>{formatEventDate(event.event_date)}</div>
                <div className={styles["event-time"]}>{event.event_time}</div>
              </div>
              <div className={styles["event-copy"]}>
                <div className={styles["event-text"]}>{event.title}</div>
                {event.details && <div className={styles["event-details"]}>{event.details}</div>}
              </div>
              <div className={styles["event-buttons"]}>
                <button type="button" className={styles.eventAction} onClick={() => startEditingEvent(event)}>
                  edit
                </button>
                <button type="button" className={styles.eventAction} onClick={() => deleteEvent(event.id)}>
                  delete
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {showEventPopup && (
        <div className={styles["event-popup"]}>
          <button type="button" className={styles["close-popup"]} onClick={closePopup}>
            x
          </button>
          <h3>{editingEvent ? "Edit event" : "Create event"}</h3>
          <p>{formatEventDate(selectedDate)}</p>
          <input
            type="time"
            value={eventTime}
            onChange={(event) => setEventTime(event.target.value)}
            className={styles.timeField}
          />
          <textarea
            placeholder="Event title"
            value={eventTitle}
            onChange={(event) => setEventTitle(event.target.value)}
            className={styles.eventTextarea}
          />
          <textarea
            placeholder="Optional details"
            value={eventDetails}
            onChange={(event) => setEventDetails(event.target.value)}
            className={styles.eventTextarea}
          />
          <button type="button" className={styles["event-popup-btn"]} onClick={saveEvent}>
            {editingEvent ? "save changes" : "add event"}
          </button>
        </div>
      )}
    </div>
  );
};

export default CalendarPage;
