import apiClient from '../services/apiClient';

// apiClient resolves to { data, status, headers, response }; callers want data.
const data = res => res.data;
const base = patientId => `/growth/patient/${patientId}`;

export const getSummary = patientId =>
  apiClient.get(base(patientId)).then(data);

export const setSex = (patientId, sex) =>
  apiClient.put(`${base(patientId)}/sex`, { sex }).then(data);

export const addMeasurement = (patientId, measurement) =>
  apiClient.post(`${base(patientId)}/measurements`, measurement).then(data);

export const updateHead = (patientId, id, patch) =>
  apiClient.patch(`${base(patientId)}/measurements/${id}`, patch).then(data);

export const deleteHead = (patientId, id) =>
  apiClient
    .delete(`${base(patientId)}/measurements/${id}`)
    .then(() => undefined);

export const getCurves = (chart, sex) =>
  apiClient.get(`/growth/curves/${chart}`, { params: { sex } }).then(data);

export const updateHeight = (patientId, id, patch) =>
  apiClient.patch(`${base(patientId)}/heights/${id}`, patch).then(data);

export const deleteHeight = (patientId, id) =>
  apiClient.delete(`${base(patientId)}/heights/${id}`).then(() => undefined);

// apiClient errors carry the parsed body on `.data` and a message on `.message`.
export function errorMessage(err, fallback) {
  const msg = err?.data?.detail ?? err?.message;
  return typeof msg === 'string' && msg ? msg : fallback;
}
