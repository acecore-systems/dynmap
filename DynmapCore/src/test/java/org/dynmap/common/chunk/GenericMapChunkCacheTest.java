package org.dynmap.common.chunk;

import java.util.Collections;

import org.dynmap.DynmapWorld;
import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.mockito.Mockito.CALLS_REAL_METHODS;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

public class GenericMapChunkCacheTest {
    @Test public void preservesStoredSkyLightInVanillaLitChunks() {
        assertEquals(5, readSkyLight("minecraft:full", true, false));
        assertEquals(5, readSkyLight("full", true, false));
    }

    @Test public void preservesStoredSkyLightInStarlightChunks() {
        assertEquals(5, readSkyLight("minecraft:full", false, true));
    }

    @Test public void regeneratesSkyLightWhenChunkIsNotLit() {
        assertEquals(15, readSkyLight("minecraft:full", false, false));
        assertEquals(15, readSkyLight("minecraft:features", true, false));
        assertEquals(15, readSkyLight("custom:full", true, false));
    }

    private static int readSkyLight(String status, boolean lit, boolean starlight) {
        DynmapWorld world = mock(DynmapWorld.class);
        world.worldheight = 16;
        GenericMapChunkCache cache = mock(GenericMapChunkCache.class, CALLS_REAL_METHODS);
        cache.setChunks(world, Collections.emptyList());

        byte[] skyLight = new byte[2048];
        skyLight[0] = 5;
        GenericNBTCompound section = mock(GenericNBTCompound.class);
        when(section.contains("SkyLight")).thenReturn(true);
        when(section.getByteArray("SkyLight")).thenReturn(skyLight);
        GenericNBTList sections = mock(GenericNBTList.class);
        when(sections.size()).thenReturn(1);
        when(sections.getCompound(0)).thenReturn(section);

        GenericNBTCompound chunk = mock(GenericNBTCompound.class);
        when(chunk.getString("Status")).thenReturn(status);
        when(chunk.getBoolean("isLightOn")).thenReturn(lit);
        when(chunk.contains("starlight.light_version")).thenReturn(starlight);
        when(chunk.contains("sections")).thenReturn(true);
        when(chunk.getList("sections", GenericNBTCompound.TAG_COMPOUND)).thenReturn(sections);

        return cache.parseChunkFromNBT(chunk).getBlockSkyLight(0, 0, 0);
    }
}
