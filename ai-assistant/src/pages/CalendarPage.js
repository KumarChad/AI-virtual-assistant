import React, { useState } from 'react';
import styles from '../styles/calendar.module.css';

const CalendarPage = () => {
  const daysofweek = ["Son", 'Mun', 'Tyu', 'Wen', 'Thr', 'Fir', 'Cat']
  const months = ["January","Febuary","March","April","May","June","July","August","September","October","November","December",]

  const currentDate = new Date();
  const [currentMonth, setCurrentMonth] = useState(currentDate.getMonth())
  const [currentYear, setCurrentYear] = useState(currentDate.getFullYear())
  const [selectedDate, setSelectedDate] = useState(currentDate)
  const [showEventPopup, setShowEventPopup] = useState(false)
  const [events, setEvents] = useState([])
  const [eventTime, setEventTime] = useState({hours:'00', minutes:'00'})
  const [eventText, setEventText] = useState('')
  const [editingEvent, setEditingEvent] = useState(null)

  const dayinmonth = new Date(currentYear, currentMonth+1, 0).getDate()
  const firstdayofmonth = new Date(currentYear, currentMonth, 1).getDay()

  const prevmonth = () => {
    setCurrentMonth((prevmonth) => (prevmonth === 0 ? 11 : prevmonth-1))
    setCurrentYear((prevyear) => (currentMonth === 0 ? prevyear-1 : prevyear))
  }

  const nextmonth = () => {
    setCurrentMonth((prevmonth) => (prevmonth === 11 ? 0 : prevmonth+1))
    setCurrentYear((prevyear) => (currentMonth === 11 ? prevyear+1 : prevyear))
  }

  const handleDayClick = (day) => {
    const clickedDate = new Date(currentYear, currentMonth, day)
    const today = new Date()

    if(clickedDate >= today || issameday(clickedDate, today)){
      setSelectedDate(clickedDate)
      setShowEventPopup(true)
      setEventTime({hours:'00', minutes:'00'})
      setEventText("")
      setEditingEvent(null)
    }
  }

  const handleEventSubmit = () => {
    const newEvent = {
      id: editingEvent ? editingEvent.id : Date.now(),
      date: selectedDate,
      time: `${eventTime.hours.padStart(2, '0')}:${eventTime.minutes.padStart(2, '0')}`,
      text: eventText,
    }

    setEvents([...events, newEvent])
    setEventTime({hours:'00', minutes:'00'})
    setEventText("")
    setShowEventPopup(false)
  }

  const issameday = (date1, date2) => {
    return(
      date1.getFullYear() === date2.getFullYear() &&
      date1.getMonth() === date2.getMonth() && 
      date1.getDate() === date2.getDate()
    )
  }

  return (
    <div className={styles['calendar-app']}>
      <div className={styles.calendar}>
        <h1 className={styles.heading}>Calender</h1>
        <div className={styles['navigate-date']}>
            <h2>{months[currentMonth]},</h2>
            <h2>{currentYear}</h2>
            <div className={styles.buttons}>
                <i onClick={prevmonth}></i>
                <i onClick={nextmonth}></i>
            </div>
        </div>
        <div className={styles.calendardays}>
        <div className={styles.weekdays}>
            {daysofweek.map((day) => <span key={day}>{day}</span>)}
        </div>
        <div className={styles.Days}>
          {[...Array(firstdayofmonth).keys()].map((_, index) => (
            <span key={`empty-${index}`} />
            ))}
          {[...Array(dayinmonth).keys()].map((day) => (
            <span key={day+1} className={day + 1 === currentDate.getDate() && currentMonth === currentDate.getMonth() && currentYear === currentDate.getFullYear() ? styles['current-day'] : ""} onClick={() => handleDayClick(day+1)}>{day+1}</span>
          ))}
        </div>
        </div>
      </div>
      <div className={styles.events}>
      {showEventPopup && (<div className={styles['event-popup']}>
            <div className={styles['time-input']}>
                <div className={styles['event-popup-time']}>time</div>
                    <input type='number' name='hours' min={0} max={24} className={styles.hours} value={eventTime.hours} onChange={(e) => 
                      setEventTime({...eventTime, hours: e.target.value})}/>
                    <input type='number' name='minutes' min={0} max={60} className={styles.mins} value={eventTime.minutes} onChange={(e) =>
                      setEventTime({...eventTime, minutes: e.target.value})
                    }/>               
            </div>
                <textarea placeholder='Enter event text' value={eventText} onChange={(e) => {
                  if(e.target.value.length <= 60){
                    setEventText(e.target.value)
                  }
                }}></textarea>
                <button className={styles['event-popup-btn']} onClick={handleEventSubmit}>add event</button>
                <button className={styles['close-popup']} onClick={() => setShowEventPopup(false)}><i></i></button>
        </div>)}
        {events.map((event, index) => (
          <div className={styles.event} key={index}>
          <div className={styles['event-date-wrapper']}>
              <div className={styles['event-date']}>{`${months[event.date.getMonth()]} ${event.date.getDate()}, ${event.date.getFullYear()}`}</div>
              <div className={styles['event-time']}>{event.time}</div>
          </div>
          <div className={styles['event-text']}>{event.text}
          </div>
          <div className={styles['event-buttons']}>
              <i></i>
              <i></i>
          </div>
      </div>
        ))}

      </div>
    </div>
  )
}

export default CalendarPage
