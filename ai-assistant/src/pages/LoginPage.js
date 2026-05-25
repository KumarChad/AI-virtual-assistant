import axios from "axios";
import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { API_BASE_URL } from "../config";

const Login = () => {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const navigate = useNavigate();

  const handleSubmit = async (event) => {
    event.preventDefault();

    try {
      const result = await axios.post(
        `${API_BASE_URL}/login`,
        { name, password },
        { withCredentials: true }
      );

      if (result.data.message === "success") {
        navigate("/");
      }
    } catch (error) {
      setErrorMessage(error.response?.data?.detail || "Unable to log in.");
    }
  };

  return (
    <div>
      <form onSubmit={handleSubmit}>
        <div>
          <h1>Login</h1>
          <h4>Enter your login information below</h4>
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
          <button type="submit">login</button>
        </div>
        <p>
          Need an account? <Link to="/signup">Sign up</Link>
        </p>
      </form>
    </div>
  );
};

export default Login;
