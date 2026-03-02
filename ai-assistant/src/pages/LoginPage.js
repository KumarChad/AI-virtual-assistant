import React from 'react';
import { useState } from 'react';
import axios from 'axios';
import { useNavigate } from 'react-router-dom';

const Login = () => {
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const navigate = useNavigate();

  const handleSubmit = (e) => {
    e.preventDefault()
    axios.post('http://localhost:8000/login', {name, password}, { withCredentials: true})
    .then(result => {
      console.log(result)
      if(result.data.message === "success") {
        navigate('/')
      }
    })
    .catch(error => console.log(error))
    
  }
  return (
    <div>
      <form onSubmit={handleSubmit}>
      <div>
      <div>
        <h1>Login</h1>
        <h4>enter your login information below</h4>
      </div>
      <div>
        <div>
            <h3>username</h3>
            <input type="text" placeholder='enter username' name="username" required onChange={(e) => setName(e.target.value)}/>
        </div>
        <br />
        <div>
            <h3>password</h3>
            <input type="password" placeholder='enter password' name="password" required onChange={(e) => setPassword(e.target.value)}/>
        </div>
        <br />
        <div>
            <button type='submit'>login</button>
        </div>
      </div>

    </div> 
    </form>
    </div>
  );
};

export default Login;
