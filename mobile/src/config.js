import Constants from 'expo-constants';

export const API_URL = (Constants.expoConfig?.extra?.apiUrl || 'https://www.printhubug.com').replace(/\/+$/, '');
export const API = `${API_URL}/api/v1`;
export const VERSION = Constants.expoConfig?.version || '1.0.0';
