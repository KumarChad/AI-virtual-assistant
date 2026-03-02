import React, { useEffect, useState} from "react";
import { useNavigate } from "react-router-dom";
import axios from "axios";


const AlarmPage = () => {
    const [alarms, setAlarms] = useState([]);
    const [time, setTime] = useState("");
    const [description, setDescription] = useState("");
    const [message, setMessage] = useState("");

    const navigate = useNavigate();

    useEffect(() => {
        axios
      .get("http://localhost:8000/protected", { withCredentials: true})
      .then((response) => setMessage(response.data.message))
      .catch(() => {
        navigate("/login");
      });

        const fetchAlarm = async () => {
            try {
                const res = await fetch("http://localhost:8000/alarms/", {
                    credentials: "include"
                });
                const data = await res.json();
                setAlarms(data.alarms || []);
            }
            catch (err) {
                console.error("error fetching alarms");
                setAlarms([]);
            }
        };

        fetchAlarm();
    }, []);

    const deleteAlarm = async (alarmid) => {
        try {
            await fetch(`http://localhost:8000/alarms/${alarmid}`, {
                method: "DELETE",
            });
            setAlarms((prevAlarms) => prevAlarms.filter((alarm) => alarm.id !== alarmid));
        }
        catch (err) {
            console.error("error deleting alarm");
        }
    };

    return (
        <div>
            <h1>Active alarms</h1>
            {alarms.length === 0 ? (
                <p>No active alarms</p>
            ) : (
                <ul>
                    {alarms?.map((alarm) => (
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