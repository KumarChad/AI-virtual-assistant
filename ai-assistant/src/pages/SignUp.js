import axios from "axios";
import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { API_BASE_URL } from "../config";

const Signup = () => {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const navigate = useNavigate();

  const saveData = async (event) => {
    event.preventDefault();

    try {
      await axios.post(
        `${API_BASE_URL}/signup`,
        { name, email, password },
        { withCredentials: true }
      );
      navigate("/login");
    } catch (error) {
      setErrorMessage(error.response?.data?.detail || "Unable to create account.");
    }
  };

  return (
    <div>
      <form onSubmit={saveData}>
        <div>
          <h1>Signup</h1>
          <h4>Enter your new account info below</h4>
        </div>
        {errorMessage && <p>{errorMessage}</p>}
        <div>
          <h3>Username</h3>
          <input
            type="text"
            placeholder="Enter username"
            name="username"
            required
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <br />
        <div>
          <h3>Email</h3>
          <input
            type="email"
            placeholder="Enter email"
            name="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>
        <br />
        <div>
          <h3>Password</h3>
          <input
            type="password"
            placeholder="Enter password"
            name="password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </div>
        <br />
        <div>
          <button type="submit">submit</button>
        </div>
        <p>
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </form>
    </div>
  );
};

export default Signup;
