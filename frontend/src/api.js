import axios from 'axios'

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
  withCredentials: true,
  headers: { 'X-Hub-Request': '1' },
})

export function message(error) {
  const detail = error.response?.data?.detail
  return typeof detail === 'string' ? detail : 'Request failed. Check the connection and try again.'
}
