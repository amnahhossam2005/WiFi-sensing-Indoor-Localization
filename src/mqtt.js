import mqtt from 'mqtt'

/**
 * Settings come from public/mqtt.json, which can be edited without touching code:
 *   source     "auto" (simulate until the first real message), "mqtt" or "simulator"
 *   topic      where the ESP32 publishes {"id":"p1","event":"walking","x":2.5,"y":1}
 *   localUrl   broker used when the page is opened over http (localhost)
 *   hostedUrl  broker used when the page is opened over https; must be wss://
 * Everyone who opens the page can read this file, so any login in it should
 * only be allowed to subscribe.
 */
export async function loadConfig() {
  try {
    const response = await fetch(`${import.meta.env.BASE_URL}mqtt.json`, { cache: 'no-store' })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    return await response.json()
  } catch (error) {
    console.warn('Could not read mqtt.json, using the simulator:', error)
    return { source: 'simulator' }
  }
}

/** Returns false if there is no usable broker for this page. */
export function connectMqtt(config, { onEvent, onStatus }) {
  const secure = location.protocol === 'https:'
  const url = secure ? config.hostedUrl : config.localUrl
  if (!url || !config.topic) return false
  if (secure && !url.startsWith('wss://')) {
    console.warn('An https page can only use a wss:// broker, not', url)
    return false
  }

  const client = mqtt.connect(url, {
    username: config.username || undefined,
    password: config.password || undefined,
    reconnectPeriod: 3000,
  })
  client.on('connect', () => {
    client.subscribe(config.topic, (error, granted) => {
      const refused = error || granted?.some(({ qos }) => qos >= 128)
      if (refused) console.warn('Could not subscribe to', config.topic, error ?? '')
      onStatus(!refused)
    })
  })
  client.on('close', () => onStatus(false))
  client.on('error', (error) => console.warn('MQTT:', error.message))
  client.on('message', (topic, payload) => {
    let message
    try {
      message = JSON.parse(payload.toString())
    } catch {
      console.warn('Ignoring message that is not JSON:', payload.toString())
      return
    }
    if (message && typeof message === 'object') onEvent(message)
    else console.warn('Ignoring message that is not a JSON object:', message)
  })
  return true
}
