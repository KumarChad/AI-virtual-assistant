import React, { useState } from 'react';
import {Link, useNavigate} from 'react-router-dom'
import axios from 'axios'

const Signup = () => {
    const [name, setName] = useState('');
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const navigate = useNavigate();

    const savedata = (e) => {
      e.preventDefault();
      axios.post('http://localhost:8000/signup', {name, email, password}, { withCredentials: true})
        .then(result => {
        console.log(result);
        navigate('/login');
        })
        .catch(error => console.log(error))
    }
  return (
    <div>
      <form onSubmit={savedata}>
      <div>
        <h1>Signup</h1>
        <h4>enter your new account info below</h4>
      </div>
      <div>
        <div>
            <h3>username</h3>
            <input type="text" placeholder='enter username' name="username" required onChange={(e) => setName(e.target.value)}/>
        </div>
        <br />
        <div>
            <h3>email</h3>
            <input type="text" placeholder='enter email' name="email" required onChange={(e) => setEmail(e.target.value)}/>
        </div>
        <br />
        <div>
            <h3>password</h3>
            <input type="password" placeholder='enter password' name="password" required onChange={(e) => setPassword(e.target.value)}/>
        </div>
        <br />
        <div>
            <button type='submit'>submit</button>
        </div>
      </div>
      </form>
    </div> 
  );
};

export default Signup;

