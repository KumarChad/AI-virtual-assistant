import axios from "axios";
import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { API_BASE_URL } from "../config";

const AlarmPage = () => {
  const [alarms, setAlarms] = useState([]);
  const [time, setTime] = useState("");
  const [label, setLabel] = useState("");
  const [statusMessage, setStatusMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");

  const navigate = useNavigate();

  const fetchAlarms = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/alarms/`, {
        credentials: "include",
      });
      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || "Unable to fetch alarms.");
      }

      setAlarms(data.alarms || []);
      setErrorMessage("");
    } catch (err) {
      setErrorMessage(err.message || "Unable to fetch alarms.");
      setAlarms([]);
    }
  };

  useEffect(() => {
    axios
      .get(`${API_BASE_URL}/protected`, { withCredentials: true })
      .then((response) => setStatusMessage(response.data.message))
      .catch(() => {
        navigate("/login");
      });

    fetchAlarms();
  }, [navigate]);

  const createAlarm = async (event) => {
    event.preventDefault();

    try {
      const res = await fetch(`${API_BASE_URL}/alarms/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({
          time,
          label: label.trim() || "Alarm",
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Unable to create alarm.");
      }

      setTime("");
      setLabel("");
      setStatusMessage(data.message || "Alarm created successfully.");
      setErrorMessage("");
      await fetchAlarms();
    } catch (err) {
      setErrorMessage(err.message || "Unable to create alarm.");
    }
  };

  const deleteAlarm = async (alarmId) => {
    try {
      const res = await fetch(`${API_BASE_URL}/alarms/${alarmId}`, {
        method: "DELETE",
        credentials: "include",
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Unable to delete alarm.");
      }

      setStatusMessage(data.message || "Alarm deleted successfully.");
      setAlarms((prevAlarms) => prevAlarms.filter((alarm) => alarm.id !== alarmId));
      setErrorMessage("");
    } catch (err) {
      setErrorMessage(err.message || "Unable to delete alarm.");
    }
  };

  return (
    <div>
      <button onClick={() => navigate("/")}>back to assistant</button>
      <h1>Active alarms</h1>
      {statusMessage && <p>{statusMessage}</p>}
      {errorMessage && <p>{errorMessage}</p>}

      <form onSubmit={createAlarm}>
        <input type="time" value={time} onChange={(event) => setTime(event.target.value)} required />
        <input
          type="text"
          placeholder="Alarm label"
          value={label}
          onChange={(event) => setLabel(event.target.value)}
        />
        <button type="submit">Create alarm</button>
      </form>

      {alarms.length === 0 ? (
        <p>No active alarms</p>
      ) : (
        <ul>
          {alarms.map((alarm) => (
            <li key={alarm.id}>
              {alarm.time} - {alarm.label || "No label"}
              <button onClick={() => deleteAlarm(alarm.id)}>delete</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

export default AlarmPage;
