"""Layer-section screen for the support-free R3 retainer print orientation.

This is a geometric screen, not a slicer or a physical bridging test.
Distances are raster estimates at 0.05 mm pitch; estimated spans assume
support at both ends and must be checked in Bambu Studio and on the print.
"""
import math

import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import distance_transform_edt


def polygon_area(points):
    return .5*np.sum(points[:,0]*np.roll(points[:,1],-1)-points[:,1]*np.roll(points[:,0],-1))


def section_mask(section,origin,size,pitch):
    im=Image.new('1',size,0);draw=ImageDraw.Draw(im)
    contours=section.to_polygons()
    for points in sorted(contours,key=lambda p:abs(polygon_area(p)),reverse=True):
        pixels=(np.asarray(points)-origin)/pitch
        draw.polygon([tuple(v) for v in pixels],fill=int(polygon_area(points)>0))
    return np.asarray(im,dtype=bool)


def screen(model):
    g=model.g;p=model.p
    s=g.rotate(model.parts['board_retainer'][0],(-90,0,0))
    bounds=np.array(s.bounding_box()).reshape(2,3)
    s=g.move(s,(0,0,-bounds[0,2]))
    height=bounds[1,2]-bounds[0,2]
    pitch=.05;layer=.2
    origin=bounds[0,:2]-.5
    size=tuple(np.ceil((bounds[1,:2]-origin+.5)/pitch).astype(int)+1)
    previous=None;previous_mask=None;maximum=0.;floating=[];rows=[]
    for h in np.arange(.1,height,layer):
        current=s.slice(float(h));mask=section_mask(current,origin,size,pitch)
        if not mask.any():continue
        reach=0.
        if previous is not None:
            unsupported=mask & ~previous_mask
            if unsupported.any():
                distances=distance_transform_edt(~previous_mask)*pitch
                reach=float(distances[unsupported].max())
                maximum=max(maximum,reach)
            support=previous.offset(.25)
            for component in current.decompose():
                if component.area()>.005 and (component ^ support).area()<1e-5:
                    floating.append({'height_mm':float(h),'area_mm2':float(component.area())})
        rows.append({'height_mm':round(float(h),3),'section_area_mm2':float(current.area()),
                     'max_unsupported_reach_mm':reach})
        previous=current;previous_mask=mask
    # Analytic chord through the actual radial clearance windows at the lip.
    chord=2*20.2*math.sin(math.radians(p['retainer_post_window_half_angle_deg']))
    areas=[]
    for y in np.arange(-2,5.801,.2):
        areas.append(s.slice(float(p['retainer_tab_rear_y']-y)).area())
    return {'pass':maximum<=4.0 and not floating and chord<=8.0 and min(areas)>=200,
            'layer_height_mm':layer,'raster_pitch_mm':pitch,
            'max_unsupported_reach_mm':maximum,
            'twice_reach_span_estimate_mm':2*maximum,'window_chord_at_lip_mm':chord,
            'minimum_working_wall_section_mm2':float(min(areas)),
            'floating_sections':floating,'layers':rows,
            'native_slicer_verified':False,'physical_bridging_verified':False,
            'note':'Section screen only. Span estimate assumes both ends supported; inspect actual bridges in Bambu Studio.'}
