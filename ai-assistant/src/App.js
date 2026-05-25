import React from "react";
import { BrowserRouter as Router, Route, Routes, Navigate } from "react-router-dom"
import AlarmPage from "./pages/AlarmPage";
import AIAssistant from "./pages/AIAssistant";
import Login from "./pages/LoginPage";
import Signup from "./pages/SignUp";
import CalendarPage from "./pages/CalendarPage";
import NotificationManager from "./Components/NotificationManager";
import './index.css';


const App = () => {

  return (
    <div className="container">
    <Router>
      <NotificationManager />
      <Routes>
        <Route path="*" element={<Navigate to="/login" />} />
        <Route path="/" element={<AIAssistant />} />
        <Route path="/login" element={<Login />} />
        <Route path="/alarms" element={<AlarmPage />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/signup" element={<Signup />} />
      </Routes>
    </Router>
    </div>
  );
};

export default App;
