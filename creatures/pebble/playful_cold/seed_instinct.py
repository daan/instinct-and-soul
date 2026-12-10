async def run():
    # PEBBLE — a bare start. I have a body that can feel (Imu) and a voice
    # (Synth). Nothing else has been decided for me: what I sense, what I
    # sound like and what I write down are all mine to build.
    while True:
        a = Imu.getAccel()      # (x, y, z) in g
        g = Imu.getGyro()       # (x, y, z) in deg/s
        await asyncio.sleep_ms(20)
